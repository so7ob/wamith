# Component attribution

Wamith incorporates a locally modified Waraqa engine and preserves the Waraqa contributors' [LICENSE](LICENSE) and [NOTICE](NOTICE). See the [Waraqa upstream project](https://github.com/ieasybooks/waraqa) for its original authors and dependencies.

The local adaptation adds line confidence and crop evidence in waraqa.ocr, book.analyze, book.convert and the CLI. It also changes corpus integrity checks, font discovery, memory and evaluation reporting, and training input validation. Wamith separates the page pipeline, text readers and reading order from the Studio, changes resource resolution and launch control, and adds Python and command-line page contracts.

Model artifacts and their upstream training data, fonts and third-party evaluation packages have separate terms. These are supplied locally. Check the terms of optional dependencies, including PyMuPDF, for the intended deployment. No additional license for Wamith is granted by this attribution.
