from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions

def inspect_structure():
    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_ocr = False
    
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
        }
    )
    
    print("Converting dummy.pdf...")
    result = converter.convert("dummy.pdf")
    doc = result.document
    
    print("\n--- Document Texts Inspection ---")
    # Try to iterate over texts and find headers
    for item, level in doc.iterate_items():
        if hasattr(item, 'text'):
            print(f"Item: {item.text[:50]}... | Label: {getattr(item, 'label', 'N/A')} | Page: {item.prov[0].page_no if item.prov else 'N/A'}")

if __name__ == "__main__":
    inspect_structure()
