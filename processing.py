import os
import re
from pathlib import Path
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions, TableStructureOptions
from docling.datamodel.document import ConversionResult
import pypdf
import markdown
from weasyprint import HTML
import fitz  # pymupdf
import base64
from openai import AsyncOpenAI
from dotenv import load_dotenv
import asyncio
from database import save_document, update_document_status, save_chapter

load_dotenv()


def generate_filename_prefix(title: str, fallback_index: int, seen_prefixes: set) -> str:
    """
    Generate a smart filename prefix based on the chapter title.

    - Frontmatter/Preface/Acknowledgements/Introduction → A00_, A01_, A02_...
    - Chapter N / Lecture N → C{N:02d}_
    - Part N → P{N:02d}_
    - Appendix (with optional number/letter) → Z01_, Z02_...
    - Bibliography/Index/Notes/References/Further reading → Z90_, Z91_...
    - Unknown → M{fallback_index:02d}_ (middle, sorts between A and Z)

    Returns a prefix like "C03_" or "A01_"
    """
    title_lower = title.lower().strip()

    # Frontmatter patterns (sort first with A prefix)
    frontmatter_patterns = [
        'frontmatter', 'front matter', 'title page', 'copyright',
        'dedication', 'epigraph', 'table of contents', 'contents',
        'list of figures', 'list of tables', 'preface', 'foreword',
        'acknowledgement', 'acknowledgment', 'introduction', 'prologue'
    ]

    # Back matter patterns (sort last with Z90+ prefix)
    backmatter_patterns = [
        'bibliography', 'references', 'works cited', 'notes', 'endnotes',
        'further reading', 'index', 'glossary', 'afterword', 'epilogue',
        'about the author', 'colophon'
    ]

    # Check for chapter/lecture number pattern
    chapter_match = re.search(r'\b(?:chapter|lecture|ch\.?)\s*(\d+)', title_lower)
    if chapter_match:
        num = int(chapter_match.group(1))
        prefix = f"C{num:02d}_"
        if prefix not in seen_prefixes:
            seen_prefixes.add(prefix)
            return prefix

    # Check for part number pattern
    part_match = re.search(r'\bpart\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b', title_lower)
    if part_match:
        num_str = part_match.group(1)
        word_to_num = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5,
                       'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10}
        num = word_to_num.get(num_str, int(num_str) if num_str.isdigit() else 1)
        prefix = f"P{num:02d}_"
        if prefix not in seen_prefixes:
            seen_prefixes.add(prefix)
            return prefix

    # Check for appendix pattern
    appendix_match = re.search(r'\bappendix\s*([a-z]|\d+)?', title_lower)
    if appendix_match:
        suffix = appendix_match.group(1)
        if suffix:
            if suffix.isdigit():
                num = int(suffix)
            else:
                num = ord(suffix) - ord('a') + 1
        else:
            # Find next available Z prefix for appendix
            num = 1
            while f"Z{num:02d}_" in seen_prefixes:
                num += 1
        prefix = f"Z{num:02d}_"
        if prefix not in seen_prefixes:
            seen_prefixes.add(prefix)
            return prefix

    # Check for frontmatter
    for pattern in frontmatter_patterns:
        if pattern in title_lower:
            # Find next available A prefix
            num = 0
            while f"A{num:02d}_" in seen_prefixes:
                num += 1
            prefix = f"A{num:02d}_"
            seen_prefixes.add(prefix)
            return prefix

    # Check for backmatter
    for pattern in backmatter_patterns:
        if pattern in title_lower:
            # Use Z90+ for backmatter (after appendices)
            num = 90
            while f"Z{num:02d}_" in seen_prefixes:
                num += 1
            prefix = f"Z{num:02d}_"
            seen_prefixes.add(prefix)
            return prefix

    # Fallback: use M (middle) prefix with fallback index
    prefix = f"M{fallback_index:02d}_"
    if prefix in seen_prefixes:
        num = fallback_index
        while f"M{num:02d}_" in seen_prefixes:
            num += 1
        prefix = f"M{num:02d}_"
    seen_prefixes.add(prefix)
    return prefix

async def process_pdf(file_path: str, method: str, model: str, output_dir: str):
    """
    Main entry point for processing a PDF.
    method: 'docling', 'ai', or 'split'
    """
    file_path = Path(file_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Create DB record
    doc_id = save_document(file_path.name, method, model)

    try:
        if method == 'docling':
            results = await _process_extract_text(file_path, output_dir, doc_id)
        elif method == 'ai':
            results = await _process_ai_extract(file_path, model, output_dir, doc_id)
        elif method == 'ai_split':
            results = await _process_ai_split(file_path, model, output_dir, doc_id)
        else:
            results = await _process_split_original(file_path, output_dir, doc_id)
            
        update_document_status(doc_id, "completed")
        return results
    except Exception as e:
        update_document_status(doc_id, f"failed: {str(e)}")
        raise e

async def _process_ai_split(file_path: Path, model: str, output_dir: Path, doc_id: int):
    """
    Uses Vision LLM to analyze pages and identify chapter start points for splitting.
    """
    client = AsyncOpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=os.getenv("OPENROUTER_API_KEY"),
    )

    doc = fitz.open(file_path)
    print(f"Analyzing {file_path} with AI model {model} for splitting...")

    # Smaller batches for better accuracy
    BATCH_SIZE = 10
    total_pages = len(doc)

    chapter_starts = []  # List of {'title': ..., 'pdf_page_index': ...}

    sem = asyncio.Semaphore(3)  # Lower concurrency for reliability

    async def analyze_batch(start, end):
        async with sem:
            print(f"Analyzing batch: pages {start} to {end-1} (PDF indices)...")
            messages_content = []

            # Build a clear list of pages for the AI
            page_list = ", ".join([str(i) for i in range(start, end)])
            messages_content.append({
                "type": "text",
                "text": f"I'm showing you {end - start} consecutive pages from a PDF. The PDF page indices are: {page_list}. Identify which pages are the FIRST page of a new chapter or major section."
            })

            for page_idx in range(start, end):
                page = doc[page_idx]
                # Higher resolution for text clarity
                pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
                img_data = pix.tobytes("png")
                base64_image = base64.b64encode(img_data).decode('utf-8')
                messages_content.append({
                    "type": "text",
                    "text": f"=== PAGE {page_idx} ==="
                })
                messages_content.append({
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{base64_image}"
                    }
                })

            try:
                response = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {
                            "role": "system",
                            "content": """You are a document structure analyzer. Your job is to identify pages that START a new chapter or major section.

A page is a CHAPTER START if it has:
- A prominent chapter heading like "Chapter 1", "CHAPTER ONE", "Chapter I", "1. Title", etc.
- A major section title like "Preface", "Introduction", "Conclusion", "Appendix", "Bibliography", "Index", "Part One"
- The page typically has extra whitespace before the title, or the title is in large/bold font

A page is NOT a chapter start if:
- It just has a "running header" (small repeated text at top of every page)
- It continues text from the previous page
- It has subheadings within a chapter (like "1.1 Subsection")

OUTPUT FORMAT - Return valid JSON:
{"chapters": [{"title": "Chapter 1: The Beginning", "pdf_page_index": 5}, {"title": "Chapter 2: The Middle", "pdf_page_index": 23}]}

CRITICAL: The "pdf_page_index" must EXACTLY match the number shown in "=== PAGE X ===" above each image.

If no chapters start in these pages, return: {"chapters": []}"""
                        },
                        {
                            "role": "user",
                            "content": messages_content
                        }
                    ],
                    response_format={"type": "json_object"},
                    max_tokens=2000
                )
                content = response.choices[0].message.content
                # Clean up markdown code blocks if present
                if content.startswith("```json"):
                    content = content[7:]
                if content.startswith("```"):
                    content = content[3:]
                if content.endswith("```"):
                    content = content[:-3]
                content = content.strip()

                import json
                data = json.loads(content)
                chapters = data.get('chapters', [])

                # Validate page indices are in range
                valid_chapters = []
                for ch in chapters:
                    idx = ch.get('pdf_page_index')
                    if idx is not None and start <= idx < end:
                        valid_chapters.append(ch)
                        print(f"  Found: '{ch['title']}' at page {idx}")
                    else:
                        print(f"  Warning: Invalid page index {idx} for '{ch.get('title', '?')}' (expected {start}-{end-1})")

                return valid_chapters
            except Exception as e:
                print(f"Error analyzing batch {start}-{end}: {e}")
                return []

    batches = []
    for i in range(0, total_pages, BATCH_SIZE):
        batches.append((i, min(i + BATCH_SIZE, total_pages)))
        
    results = await asyncio.gather(*[analyze_batch(s, e) for s, e in batches])
    
    for batch_res in results:
        chapter_starts.extend(batch_res)
        
    # Sort by page index
    chapter_starts.sort(key=lambda x: x['pdf_page_index'])
    
    # Always ensure we have a start at 0 (or 1 if we use 1-based logic, but pypdf is 0-based)
    # If the first chapter detected is at page 5, we need to handle pages 0-4 (Frontmatter)
    if not chapter_starts or chapter_starts[0]['pdf_page_index'] > 0:
        chapter_starts.insert(0, {'title': 'Frontmatter', 'pdf_page_index': 0})
        
    # Deduplicate (sometimes AI might hallucinate same chapter in adjacent batches if overlap, but here no overlap)
    # But let's just ensure unique page indices
    unique_starts = {}
    for ch in chapter_starts:
        idx = ch['pdf_page_index']
        if idx not in unique_starts:
            unique_starts[idx] = ch['title']
            
    sorted_pages = sorted(unique_starts.keys())
    
    # Split using pypdf (sync wrapper)
    def split_pdf_sync():
        reader = pypdf.PdfReader(file_path)
        generated_files = []
        seen_prefixes = set()

        for i, start_page in enumerate(sorted_pages):
            end_page = sorted_pages[i+1] if i + 1 < len(sorted_pages) else total_pages

            writer = pypdf.PdfWriter()
            for p in range(start_page, end_page):
                if p < total_pages:
                    writer.add_page(reader.pages[p])

            title = unique_starts[start_page]
            safe_title = "".join([c for c in title if c.isalnum() or c in (' ', '-', '_')]).strip()
            if not safe_title:
                safe_title = f"Chapter_{i+1}"
            prefix = generate_filename_prefix(title, i + 1, seen_prefixes)
            filename = f"{prefix}{safe_title}.pdf"
            out_path = output_dir / filename

            with open(out_path, "wb") as f:
                writer.write(f)
            generated_files.append(out_path)

            save_chapter(doc_id, title, "", start_page, out_path)

        return generated_files

    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, split_pdf_sync)

async def _process_ai_extract(file_path: Path, model: str, output_dir: Path, doc_id: int):
    """
    Uses OpenRouter AI to OCR pages, clean up content, and create chapters.
    Processes pages in parallel batches.
    """
    client = AsyncOpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=os.getenv("OPENROUTER_API_KEY"),
    )
    
    doc = fitz.open(file_path)
    print(f"Processing {file_path} with AI model {model}...")
    
    BATCH_SIZE = 10
    total_pages = len(doc)
    
    # Create batches
    batches = []
    for i in range(0, total_pages, BATCH_SIZE):
        batch_end = min(i + BATCH_SIZE, total_pages)
        batches.append((i, batch_end))
        
    # Process batches in parallel with a semaphore to limit concurrency
    sem = asyncio.Semaphore(5) # Max 5 concurrent requests
    
    async def process_batch(start, end):
        async with sem:
            print(f"Processing batch: pages {start + 1} to {end}...")
            messages_content = []
            messages_content.append({"type": "text", "text": f"Transcribe pages {start+1} to {end}."})
            
            for page_idx in range(start, end):
                page = doc[page_idx]
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
                img_data = pix.tobytes("png")
                base64_image = base64.b64encode(img_data).decode('utf-8')
                messages_content.append({
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{base64_image}"
                    }
                })
            
            try:
                response = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {
                            "role": "system",
                            "content": f"You are a professional book digitizer. You are provided with {end - start} sequential pages of a book. Transcribe them into a single continuous Markdown document. \n\nRULES:\n1. Ignore running headers, footers, page numbers, and frontmatter.\n2. Merge text across page boundaries seamlessly. Do not break sentences.\n3. Mark NEW chapters with '# ' (H1) and subchapters with '## ' (H2).\n4. IMPORTANT: If a page starts with a header that is just the continuation of the current chapter (e.g. the chapter title repeated at the top), DO NOT mark it with '# '. Just transcribe the text as a continuation.\n5. Do not add any conversational text, just the transcription."
                        },
                        {
                            "role": "user",
                            "content": messages_content
                        }
                    ],
                    max_tokens=4000
                )
                return (start, response.choices[0].message.content)
            except Exception as e:
                print(f"Error processing batch {start+1}-{end}: {e}")
                return (start, f"<!-- Error processing batch {start+1}-{end} -->")

    # Run all batches
    results = await asyncio.gather(*[process_batch(start, end) for start, end in batches])
    
    # Sort results by start page to ensure order
    results.sort(key=lambda x: x[0])
    full_markdown = [r[1] for r in results]

    full_text = "\n\n".join(full_markdown)
    
    # Debug: Save raw output
    (output_dir / "debug_raw_ai_output.md").write_text(full_text)
    
    return _split_markdown_to_chapters(full_text, output_dir, doc_id)

def _split_markdown_to_chapters(full_md: str, output_dir: Path, doc_id: int):
    """
    Helper to split a big markdown string into chapters and PDF files.
    """
    chapters = []
    current_chapter = {"title": "Introduction", "content": []}
    
    lines = full_md.split('\n')
    current_md_lines = []
    
    for line in lines:
        if line.strip().startswith('# ') or line.strip().startswith('## '):
            new_title = line.strip().lstrip('#').strip()
            
            if new_title.lower() == current_chapter["title"].lower():
                continue
                
            if current_md_lines:
                if any(l.strip() for l in current_md_lines):
                    chapters.append({
                        "title": current_chapter["title"],
                        "content": "\n".join(current_md_lines)
                    })
            current_chapter["title"] = new_title
            current_md_lines = [line]
        else:
            current_md_lines.append(line)
            
    if current_md_lines and any(l.strip() for l in current_md_lines):
        chapters.append({
            "title": current_chapter["title"],
            "content": "\n".join(current_md_lines)
        })
        
    generated_files = []
    seen_prefixes = set()

    for i, chap in enumerate(chapters):
        safe_title = "".join([c for c in chap["title"] if c.isalnum() or c in (' ', '-', '_')]).strip()
        if not safe_title:
            safe_title = f"Chapter_{i+1}"

        prefix = generate_filename_prefix(chap["title"], i + 1, seen_prefixes)
        filename = f"{prefix}{safe_title}"

        md_file = output_dir / f"{filename}.md"
        md_file.write_text(chap["content"])

        html = markdown.markdown(chap["content"], extensions=['tables', 'fenced_code'])
        styled_html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: sans-serif; line-height: 1.6; padding: 2em; }}
                h1 {{ color: #333; border-bottom: 1px solid #eee; padding-bottom: 0.3em; }}
                h2 {{ color: #444; margin-top: 1.5em; }}
                pre {{ background: #f4f4f4; padding: 1em; border-radius: 5px; overflow-x: auto; }}
                table {{ border-collapse: collapse; width: 100%; margin: 1em 0; }}
                th, td {{ border: 1px solid #ddd; padding: 8px; }}
                th {{ background-color: #f2f2f2; }}
            </style>
        </head>
        <body>
            {html}
        </body>
        </html>
        """

        pdf_file = output_dir / f"{filename}.pdf"
        HTML(string=styled_html).write_pdf(pdf_file)
        generated_files.append(pdf_file)

        # Save to DB
        save_chapter(doc_id, chap["title"], chap["content"], 0, pdf_file) # Page 0 as placeholder for now

    return generated_files

async def _process_extract_text(file_path: Path, output_dir: Path, doc_id: int):
    """
    Uses Docling to extract text, create MD files per chapter, and export to PDF.
    """
    # Docling is synchronous, so we run it in a thread executor if we want to be truly async,
    # but for now just running it blocking is fine as we are in a worker process usually.
    # However, FastHTML might block. Let's wrap it if needed, but simple await is fine for now.
    
    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_ocr = True
    pipeline_options.do_table_structure = True
    pipeline_options.table_structure_options.do_cell_matching = True

    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
        }
    )
    
    print(f"Converting {file_path}...")
    # Run in executor to avoid blocking event loop
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, converter.convert, file_path)
    doc = result.document
    
    full_md = doc.export_to_markdown()
    return _split_markdown_to_chapters(full_md, output_dir, doc_id)


async def _process_split_original(file_path: Path, output_dir: Path, doc_id: int):
    """
    Detects chapter breaks and splits the original PDF.
    """
    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_ocr = False # Optimization
    
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
        }
    )
    
    print(f"Analyzing structure of {file_path}...")
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, converter.convert, file_path)
    doc = result.document
    
    # Identify split points (page numbers)
    split_pages = set()
    split_pages.add(1) # Always start at page 1
    
    chapter_titles = {} # Map page -> title
    
    for item, level in doc.iterate_items():
        if hasattr(item, 'label') and item.label == 'section_header':
             # We assume any section header starts a chapter for now.
             # In a real app, we might check hierarchy level.
             if item.prov:
                 page = item.prov[0].page_no
                 split_pages.add(page)
                 if page not in chapter_titles:
                     chapter_titles[page] = item.text.strip()

    sorted_pages = sorted(list(split_pages))
    
    # Split the PDF using pypdf
    # pypdf operations are fast enough to run in thread or even main loop for small docs,
    # but better safe in executor
    def split_pdf_sync():
        reader = pypdf.PdfReader(file_path)
        total_pages = len(reader.pages)
        generated_files = []
        seen_prefixes = set()

        for i, start_page in enumerate(sorted_pages):
            end_page = sorted_pages[i+1] if i + 1 < len(sorted_pages) else total_pages + 1

            # pypdf uses 0-indexed pages
            pypdf_start = start_page - 1
            pypdf_end = end_page - 1

            if pypdf_start >= total_pages:
                break

            writer = pypdf.PdfWriter()
            for p in range(pypdf_start, min(pypdf_end, total_pages)):
                writer.add_page(reader.pages[p])

            title = chapter_titles.get(start_page, f"Chapter_{i+1}")
            safe_title = "".join([c for c in title if c.isalnum() or c in (' ', '-', '_')]).strip()
            if not safe_title:
                safe_title = f"Chapter_{i+1}"
            prefix = generate_filename_prefix(title, i + 1, seen_prefixes)
            filename = f"{prefix}{safe_title}.pdf"
            out_path = output_dir / filename

            with open(out_path, "wb") as f:
                writer.write(f)
            generated_files.append(out_path)
            
            # Save to DB (no content for split mode, just file)
            save_chapter(doc_id, title, "", start_page, out_path)
            
        return generated_files

    return await loop.run_in_executor(None, split_pdf_sync)
