from processing import process_pdf
import os

import asyncio

async def test_extract():
    print("Testing Extract Text (Docling)...")
    results = await process_pdf("dummy.pdf", method="docling", model="", output_dir="test_output_extract")
    print("Generated files:", results)
    for f in results:
        print(f" - {f} exists: {os.path.exists(f)}")

async def test_split():
    print("\nTesting Split Original...")
    results = await process_pdf("dummy.pdf", method="split", model="", output_dir="test_output_split")
    print("Generated files:", results)

async def test_ai_mock():
    print("\nTesting AI Extract (Mock)...")
    if os.getenv("OPENROUTER_API_KEY"):
        results = await process_pdf("dummy.pdf", method="ai", model="openai/gpt-4o-mini", output_dir="test_output_ai")
        print("Generated files:", results)
    else:
        print("Skipping AI test (no API key)")

async def main():
    await test_extract()
    await test_split()
    await test_ai_mock()

if __name__ == "__main__":
    asyncio.run(main())
