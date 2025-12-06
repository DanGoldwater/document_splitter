from processing import process_pdf
import os
from pathlib import Path
import fitz
import asyncio

async def test_hegel_ai_subset():
    # Find the file first - assuming it's in the current dir or we'll pass it in
    # For this script, I'll use a placeholder path that I'll update after finding the file
    pdf_path = "Routledge - Hegel and the Phenomenology of Spirit.pdf" 
    
    if not os.path.exists(pdf_path):
        print(f"File {pdf_path} not found. Please update path.")
        return

    print(f"Testing AI Extract on {pdf_path} (First 10 pages)...")
    
    # Create a temporary subset PDF
    doc = fitz.open(pdf_path)
    subset_doc = fitz.open()
    # Extract first 10 pages
    subset_doc.insert_pdf(doc, from_page=0, to_page=9) 
    subset_path = "hegel_subset.pdf"
    subset_doc.save(subset_path)
    subset_doc.close()
    
    output_dir = "test_output_hegel_ai"
    
    try:
        results = await process_pdf(subset_path, method="ai", model="openai/gpt-5-mini", output_dir=output_dir)
        print("Generated files:", results)
        
    except Exception as e:
        print(f"Error: {e}")

async def test_hegel_ai_split():
    pdf_path = "Routledge - Hegel and the Phenomenology of Spirit.pdf" 
    if not os.path.exists(pdf_path):
        print(f"File {pdf_path} not found.")
        return

    print(f"\nTesting AI Split on {pdf_path} (First 20 pages)...")
    
    # Create a temporary subset PDF
    doc = fitz.open(pdf_path)
    subset_doc = fitz.open()
    # Extract first 20 pages
    subset_doc.insert_pdf(doc, from_page=0, to_page=19) 
    subset_path = "hegel_subset_split.pdf"
    subset_doc.save(subset_path)
    subset_doc.close()
    
    output_dir = "test_output_hegel_split"
    
    try:
        results = await process_pdf(subset_path, method="ai_split", model="openai/gpt-5-mini", output_dir=output_dir)
        print("Generated files:", results)
        
    except Exception as e:
        print(f"Error: {e}")

async def main():
    await test_hegel_ai_subset()
    await test_hegel_ai_split()

if __name__ == "__main__":
    asyncio.run(main())
