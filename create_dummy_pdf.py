from weasyprint import HTML

html_content = """
<html>
<head>
<style>
    body { font-family: sans-serif; }
    h1 { page-break-before: always; }
    h1:first-child { page-break-before: avoid; }
</style>
</head>
<body>
    <h1>Chapter 1: The Beginning</h1>
    <p>This is the first chapter.</p>
    <p>Some content here.</p>
    
    <h1>Chapter 2: The Middle</h1>
    <p>This is the second chapter.</p>
    <p>More content here.</p>
    
    <h1>Chapter 3: The End</h1>
    <p>This is the third chapter.</p>
    <p>Final content here.</p>
</body>
</html>
"""

HTML(string=html_content).write_pdf("dummy.pdf")
print("Created dummy.pdf")
