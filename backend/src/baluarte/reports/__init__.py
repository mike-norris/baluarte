"""Reports (roadmap M19, docs/REPORTING.md).

Every report is defined in code (``definitions``): its dimensions, its measures with their
formulas, its sources and its known limitations. A report reads source records into facts, one
per line it sums (``facts``), and the engine (``engine``) groups them, applies the reader's access
and withholding, and lists the exact lines behind any figure.
"""
