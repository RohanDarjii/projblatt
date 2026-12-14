(() => {
    const toolbarMarkup = `
        <span class="rich-text-toolbar-group" role="group" aria-label="Textformatierung">
            <button type="button" class="ql-bold" title="Fett" aria-label="Fett"></button>
            <button type="button" class="ql-italic" title="Kursiv" aria-label="Kursiv"></button>
            <button type="button" class="ql-underline" title="Unterstrichen" aria-label="Unterstrichen"></button>
        </span>
        <span class="rich-text-toolbar-group" role="group" aria-label="Aufzählungen und Nummerierung">
            <button type="button" class="ql-list" value="bullet" title="Aufzählungszeichen" aria-label="Aufzählungszeichen"></button>
            <button type="button" class="ql-list" value="ordered" title="Nummerierung" aria-label="Nummerierung"></button>
            <button type="button" class="ql-indent" value="-1" title="Einzug verkleinern" aria-label="Einzug verkleinern"></button>
            <button type="button" class="ql-indent" value="+1" title="Einzug vergrößern" aria-label="Einzug vergrößern"></button>
        </span>
        <span class="rich-text-toolbar-group" role="group" aria-label="Textausrichtung">
            <button type="button" class="ql-align" value="" title="Linksbündig" aria-label="Linksbündig"></button>
            <button type="button" class="ql-align" value="center" title="Zentriert" aria-label="Zentriert"></button>
            <button type="button" class="ql-align" value="right" title="Rechtsbündig" aria-label="Rechtsbündig"></button>
            <button type="button" class="ql-align" value="justify" title="Blocksatz" aria-label="Blocksatz"></button>
        </span>
        <span class="rich-text-toolbar-group" role="group" aria-label="Verlauf">
            <button type="button" class="ql-undo" title="Rückgängig" aria-label="Rückgängig">
                <svg viewBox="0 0 18 18" aria-hidden="true">
                    <path class="ql-stroke" d="M7 5 3 8l4 3M3.5 8h7a4 4 0 0 1 4 4v1"></path>
                </svg>
            </button>
            <button type="button" class="ql-redo" title="Wiederholen" aria-label="Wiederholen">
                <svg viewBox="0 0 18 18" aria-hidden="true">
                    <path class="ql-stroke" d="m11 5 4 3-4 3m3.5-3h-7a4 4 0 0 0-4 4v1"></path>
                </svg>
            </button>
            <button type="button" class="ql-clean" title="Formatierung entfernen" aria-label="Formatierung entfernen"></button>
        </span>`;

    function initializeEditor(textarea) {
        if (!window.Quill) {
            console.error("Quill could not be loaded; the plain-text field remains available.");
            return;
        }

        const wrapper = document.createElement("div");
        wrapper.className = "rich-text-widget";

        const toolbar = document.createElement("div");
        toolbar.className = "rich-text-toolbar ql-toolbar ql-snow";
        toolbar.setAttribute("role", "toolbar");
        toolbar.setAttribute("aria-label", "Aufzählungen und Nummerierung");
        toolbar.innerHTML = toolbarMarkup;

        const editorHost = document.createElement("div");
        editorHost.className = "rich-text-editor";

        textarea.insertAdjacentElement("afterend", wrapper);
        wrapper.append(toolbar, editorHost);

        const quill = new Quill(editorHost, {
            theme: "snow",
            formats: ["bold", "italic", "underline", "list", "indent", "align"],
            modules: {
                history: { userOnly: true },
                toolbar: {
                    container: toolbar,
                    handlers: {
                        undo() {
                            quill.getModule("history").undo();
                            updateHistoryButtons();
                        },
                        redo() {
                            quill.getModule("history").redo();
                            updateHistoryButtons();
                        },
                    },
                },
            },
        });

        const label = Array.from(document.querySelectorAll("label[for]"))
            .find((candidate) => candidate.htmlFor === textarea.id);
        quill.root.id = `${textarea.id}-editor`;
        quill.root.setAttribute("aria-multiline", "true");
        if (label) {
            label.htmlFor = quill.root.id;
            quill.root.setAttribute("aria-label", label.textContent.trim());
        }

        const initialHtml = textarea.value;
        if (initialHtml) {
            quill.clipboard.dangerouslyPasteHTML(initialHtml, "silent");
        }

        const undoButton = toolbar.querySelector(".ql-undo");
        const redoButton = toolbar.querySelector(".ql-redo");
        function updateHistoryButtons() {
            const history = quill.getModule("history");
            undoButton.disabled = history.stack.undo.length === 0;
            redoButton.disabled = history.stack.redo.length === 0;
        }

        quill.on("text-change", updateHistoryButtons);
        quill.on("selection-change", updateHistoryButtons);
        updateHistoryButtons();

        textarea.classList.add("rich-text-source");
        textarea.hidden = true;
        textarea.required = false;
        textarea.setAttribute("aria-hidden", "true");

        const form = textarea.form;
        if (form && !form.dataset.richTextSubmitBound) {
            form.dataset.richTextSubmitBound = "true";
            form.addEventListener("submit", () => {
                form.querySelectorAll("textarea[data-rich-text-editor]").forEach((source) => {
                    const instance = source.richTextInstance;
                    if (instance) {
                        source.value = instance.getSemanticHTML();
                    }
                });
            });
        }
        textarea.richTextInstance = quill;
    }

    document.addEventListener("DOMContentLoaded", () => {
        document.querySelectorAll("textarea[data-rich-text-editor]").forEach(initializeEditor);
    });
})();
