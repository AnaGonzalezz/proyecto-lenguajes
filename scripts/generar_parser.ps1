$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
& .\.venv\Scripts\antlr4.exe -v 4.13.2 -Dlanguage=Python3 -visitor -no-listener -Xexact-output-dir -o trazador\generado gramatica\Python3Lexer.g4 gramatica\Python3Parser.g4
Pop-Location
