# pdflatex + bibtex only; no latexmk needed
all: main.pdf
main.pdf: main.tex references.bib $(wildcard sections/*.tex figures/*.tex tables/*.tex)
	pdflatex -interaction=nonstopmode main.tex >/dev/null || true
	bibtex main
	pdflatex -interaction=nonstopmode main.tex >/dev/null || true
	pdflatex -interaction=nonstopmode main.tex >/dev/null || true
	pdflatex -interaction=nonstopmode main.tex
check:
	@grep -nE "undefined|multiply defined|^!|Overfull .hbox \([1-9][0-9]" main.log || echo "clean"
results:
	cd experiments && python run.py $(DATA)
clean:
	rm -f main.aux main.bbl main.blg main.log main.out main.toc
