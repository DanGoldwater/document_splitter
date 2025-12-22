from fasthtml.common import *
from processing import process_pdf
import uvicorn
import shutil
from pathlib import Path

app, rt = fast_app()

UPLOAD_DIR = Path("uploads")
OUTPUT_DIR = Path("outputs")
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

@rt('/')
def get():
    return Titled("PDF Chapter Splitter",
        Div(
            Form(
                Label("Select PDF:", Input(type="file", name="file", accept=".pdf", required=True)),
                
                Div(
                    H3("1. Choose Goal & Method", style="margin-bottom: 10px;"),
                    Div(
                        # Row 1: Extract
                        Div(
                            H4("Extract Content (Create New PDFs)", style="margin-bottom: 5px; color: #2c3e50;"),
                            Div(
                                Input(type="radio", id="method_docling", name="method", value="docling", checked=True, 
                                      onchange="toggleModel(this)"),
                                Label("Standard OCR (Docling)", for_="method_docling", style="font-weight: bold;"),
                                P("Fast. Extracts text and re-styles it.", style="font-size: 0.8em; color: #666; margin-left: 20px;")
                            ),
                            Div(
                                Input(type="radio", id="method_ai", name="method", value="ai", 
                                      onchange="toggleModel(this)"),
                                Label("AI Transcription (LLM)", for_="method_ai", style="font-weight: bold;"),
                                P("Slower. Uses Vision AI to transcribe and clean up.", style="font-size: 0.8em; color: #666; margin-left: 20px;")
                            ),
                            style="flex: 1; padding: 10px; background: #f8f9fa; border-radius: 5px; margin-right: 10px;"
                        ),
                        # Row 2: Split
                        Div(
                            H4("Split Document (Keep Original Pages)", style="margin-bottom: 5px; color: #2c3e50;"),
                            Div(
                                Input(type="radio", id="method_split", name="method", value="split", 
                                      onchange="toggleModel(this)"),
                                Label("Standard Split (Header Detect)", for_="method_split", style="font-weight: bold;"),
                                P("Fast. Splits based on detected headers.", style="font-size: 0.8em; color: #666; margin-left: 20px;")
                            ),
                            Div(
                                Input(type="radio", id="method_ai_split", name="method", value="ai_split", 
                                      onchange="toggleModel(this)"),
                                Label("AI Split (Visual Analysis)", for_="method_ai_split", style="font-weight: bold;"),
                                P("Smart. AI finds chapter starts visually.", style="font-size: 0.8em; color: #666; margin-left: 20px;")
                            ),
                            style="flex: 1; padding: 10px; background: #f8f9fa; border-radius: 5px;"
                        ),
                        style="display: flex; gap: 10px; margin-bottom: 15px;"
                    ),
                    Style="margin-top: 10px; border: 1px solid #ddd; padding: 15px; border-radius: 5px;"
                ),
                
                Div(
                    Label("Select AI Model:", for_="model"),
                    Select(
                        Option("Gemini 3 Pro", value="google/gemini-3-pro-preview", selected=True),
                        Option("Gemini 3 Flash", value="google/gemini-3-flash-preview"),
                        Option("Gemini 2.5 Pro", value="google/gemini-2.5-pro"),
                        Option("GPT-4o Mini", value="openai/gpt-4o-mini"),
                        Option("GPT-4o", value="openai/gpt-4o"),
                        Option("Claude 3.5 Sonnet", value="anthropic/claude-3.5-sonnet"),
                        Option("Gemini Pro 1.5", value="google/gemini-pro-1.5"),
                        name="model", id="model_select"
                    ),
                    id="model_container",
                    style="margin-top: 10px; display: none;"
                ),
                
                Button("Process", type="submit", style="margin-top: 20px; width: 100%; padding: 10px; background: #007bff; color: white; border: none; border-radius: 5px; cursor: pointer;"),
                method="post", enctype="multipart/form-data", action="/upload"
            ),
            Script("""
                function toggleModel(radio) {
                    const modelContainer = document.getElementById('model_container');
                    if (radio.value === 'ai' || radio.value === 'ai_split') {
                        modelContainer.style.display = 'block';
                    } else {
                        modelContainer.style.display = 'none';
                    }
                }
            """),
            Style="padding: 20px; border: 2px dashed #ccc; border-radius: 10px; max-width: 600px; margin: 0 auto;"
        )
    )

@rt('/upload')
async def post(file: UploadFile, method: str = 'docling', model: str = 'google/gemini-3-pro-preview'):
    file_path = UPLOAD_DIR / file.filename
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    
    # Create a unique output directory for this run
    run_output_dir = OUTPUT_DIR / file_path.stem
    # Clean up previous run if exists
    if run_output_dir.exists():
        shutil.rmtree(run_output_dir)
    run_output_dir.mkdir(parents=True, exist_ok=True)
    
    try:
        # Map old boolean to new method if needed (though form handles it)
        # Call process_pdf with new signature
        result_files = await process_pdf(str(file_path), method, model, str(run_output_dir))
        
        # Create zip archive
        shutil.make_archive(str(run_output_dir), 'zip', run_output_dir)
        zip_path = f"{run_output_dir}.zip"
        zip_filename = f"{file_path.stem}.zip"
        
        file_list = Ul(*[Li(f.name) for f in result_files])
        
        return Titled("Processing Complete",
            P(f"Processed {file.filename} using {method} mode. Found {len(result_files)} chapters."),
            H3("Generated Files:"),
            file_list,
            P(A("Download All (ZIP)", href=f"/download/{zip_filename}", style="display: inline-block; padding: 10px 20px; background: #007bff; color: white; text-decoration: none; border-radius: 5px;")),
            P(A("Go Back", href="/", style="margin-top: 20px; display: inline-block;"))
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        return Titled("Error", P(f"An error occurred: {e}"), A("Go Back", href="/"))

@rt('/download/{filename}')
async def get(filename: str):
    file_path = OUTPUT_DIR / filename
    if file_path.exists():
        return FileResponse(file_path)
    return Titled("Error", P("File not found"))

if __name__ == '__main__':
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
