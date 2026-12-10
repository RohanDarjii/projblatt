from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase

from . import pdf_fonts
from .pdf_fonts import (
    DEFAULT_FONT_ID,
    DEFAULT_FONT_SIZE,
    DEFAULT_HYPHENATION,
    FONT_REGISTRY,
    validate_pdf_formatting_settings,
)
from .utils import PDFGenerator
from .templatetags.custom_filters import linebreaks_no_hyphenation
from .views import export_project_pdf, view_project_pdf


class PDFFormattingSettingsTests(SimpleTestCase):
    def test_backward_compatible_defaults_and_allowlisted_fonts(self):
        defaults = validate_pdf_formatting_settings({})
        self.assertEqual(defaults.font_id, DEFAULT_FONT_ID)
        self.assertEqual(defaults.font_size, DEFAULT_FONT_SIZE)
        self.assertEqual(defaults.hyphenation, DEFAULT_HYPHENATION)

        for font in FONT_REGISTRY:
            with self.subTest(font=font.id):
                settings = validate_pdf_formatting_settings({"font": font.id})
                self.assertEqual(settings.font_family, font.family)
                self.assertEqual(settings.font_stack, font.css_stack)

    def test_font_size_bounds_and_rejects_non_numeric_values(self):
        self.assertEqual(validate_pdf_formatting_settings({"font_size": "8"}).font_size, 8)
        self.assertEqual(validate_pdf_formatting_settings({"font_size": "16"}).font_size, 16)
        for invalid_size in ("7", "17", "9pt", "12px", "12; color:red"):
            with self.subTest(size=invalid_size):
                self.assertEqual(
                    validate_pdf_formatting_settings(
                        {"font_size": invalid_size}
                    ).font_size,
                    DEFAULT_FONT_SIZE,
                )

    def test_rejects_untrusted_font_and_hyphenation_values(self):
        settings = validate_pdf_formatting_settings(
            {
                "font": 'Arial"; color: red; /*',
                "hyphenation": "1; color:red",
            }
        )
        self.assertEqual(settings.font_id, DEFAULT_FONT_ID)
        self.assertTrue(settings.hyphenation)
        self.assertNotIn("color", settings.font_stack)
        self.assertFalse(
            validate_pdf_formatting_settings({"hyphenation": "0"}).hyphenation
        )

    def test_description_filter_protects_urls_and_emails_without_unescaping_text(self):
        rendered = linebreaks_no_hyphenation(
            "Email team@example.de. Link https://example.de/Abwasserbehandlungsanlage.\n"
            "<script>alert(1)</script>"
        )
        self.assertIn('<span class="no-hyphen">team@example.de</span>', rendered)
        self.assertIn(
            '<span class="no-hyphen">https://example.de/Abwasserbehandlungsanlage.</span>',
            rendered,
        )
        self.assertIn("&lt;script&gt;", rendered)
        self.assertNotIn("<script>", rendered)

    def test_fontconfig_detection_reports_real_variants_and_fallbacks(self):
        inventory_output = "\n".join(
            (
                "Aptos\tRegular",
                "Aptos\tLight",
                "Aptos\tSemiBold",
                "Aptos\tBold",
                "Aptos\tItalic",
                "Aptos\tBold Italic",
                "DejaVu Sans\tBook",
                "DejaVu Serif\tBook",
                "DejaVu Sans Mono\tBook",
            )
        )

        def fontconfig_result(arguments):
            if arguments[0] == "fc-list":
                return inventory_output
            if arguments[-1] == "serif":
                return "DejaVu Serif"
            if arguments[-1] == "monospace":
                return "DejaVu Sans Mono"
            return "DejaVu Sans"

        pdf_fonts.refresh_font_availability_cache()
        with patch.object(pdf_fonts.time, "monotonic", return_value=1000), patch.object(
            pdf_fonts, "_run_fontconfig", side_effect=fontconfig_result
        ) as fontconfig:
            registry = {font["id"]: font for font in pdf_fonts.get_font_registry()}
            pdf_fonts.get_font_registry()

        aptos = registry["Aptos"]
        self.assertTrue(aptos["available"])
        self.assertEqual(aptos["supported_weights"], [300, 400, 600, 700])
        self.assertEqual(aptos["supported_styles"], ["italic", "normal"])
        self.assertFalse(registry["Arial"]["available"])
        self.assertEqual(registry["Arial"]["actual_fallback"], "DejaVu Sans")
        self.assertEqual(registry["Aptos Serif"]["actual_fallback"], "DejaVu Serif")
        self.assertEqual(
            registry["Aptos Mono"]["actual_fallback"], "DejaVu Sans Mono"
        )
        self.assertTrue(registry["Aptos Serif"]["css_stack"].endswith(", serif"))
        self.assertTrue(registry["Aptos Mono"]["css_stack"].endswith(", monospace"))
        self.assertEqual(
            sum(call.args[0][0] == "fc-list" for call in fontconfig.call_args_list),
            1,
        )
        pdf_fonts.refresh_font_availability_cache()


class ProjectPDFViewTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.project = SimpleNamespace(project_title="Engineering project")

    def test_view_and_export_share_validated_settings_and_response_filename(self):
        for endpoint, disposition in (
            (view_project_pdf, "inline"),
            (export_project_pdf, "attachment"),
        ):
            request = self.factory.get(
                "/projects/4/pdf/",
                {"font": "Aptos", "font_size": "16", "hyphenation": "0"},
            )
            request.user = SimpleNamespace(is_authenticated=True)
            with self.subTest(disposition=disposition), patch(
                "projectsheets.views.get_object_or_404", return_value=self.project
            ), patch(
                "projectsheets.views.PDFGenerator.generate_pdf",
                return_value=b"%PDF-test",
            ) as generate_pdf:
                response = endpoint(request, pk=4)

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "application/pdf")
            self.assertEqual(
                response["Content-Disposition"],
                f'{disposition}; filename="engineering-project.pdf"',
            )
            self.assertEqual(
                generate_pdf.call_args.kwargs,
                {
                    "include_images": True,
                    "font_family": "Aptos",
                    "font_size": 16,
                    "hyphenation": False,
                },
            )

    def test_pdf_endpoints_use_defaults_without_query_parameters(self):
        request = self.factory.get("/projects/4/pdf/")
        request.user = SimpleNamespace(is_authenticated=True)
        with patch(
            "projectsheets.views.get_object_or_404", return_value=self.project
        ), patch(
            "projectsheets.views.PDFGenerator.generate_pdf",
            return_value=b"%PDF-test",
        ) as generate_pdf:
            response = view_project_pdf(request, pk=4)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            generate_pdf.call_args.kwargs,
            {
                "include_images": True,
                "font_family": DEFAULT_FONT_ID,
                "font_size": DEFAULT_FONT_SIZE,
                "hyphenation": DEFAULT_HYPHENATION,
            },
        )

    def test_pdf_endpoints_remain_login_protected(self):
        request = self.factory.get("/projects/4/pdf/")
        request.user = SimpleNamespace(is_authenticated=False)
        with patch("projectsheets.views.PDFGenerator.generate_pdf") as generate_pdf:
            response = view_project_pdf(request, pk=4)
        self.assertEqual(response.status_code, 302)
        generate_pdf.assert_not_called()


class PDFRenderingTests(SimpleTestCase):
    def _project(self, language):
        return SimpleNamespace(
            language=language,
            project_title="Wasserwirtschaft und Abwasserbehandlung",
            project_number="DE-100",
            object_name="Infrastrukturprojekt",
            client_info="Auftraggeber GmbH",
            partner_companies="Planung und Durchführung",
            country="Deutschland",
            location="Köln",
            date_from=date(2020, 1, 1),
            date_until=None,
            task_description="Die Planung der Abwasserbehandlungsanlage berücksichtigt "
            "sämtliche technischen Anforderungen.",
            performance_description="Durchführung und Überwachung der Arbeiten.",
            tech_value_text="Qualität und Nachhaltigkeit.",
            total_fee="100 EUR",
            images=SimpleNamespace(exists=lambda: False, all=lambda: []),
        )

    def test_template_uses_document_language_and_hyphenation_choice(self):
        for language in ("de", "en", "fr", "es"):
            project = self._project(language)
            with self.subTest(language=language), patch(
                "projectsheets.utils.HTML"
            ) as html:
                html.return_value.write_pdf.return_value = b"%PDF-test"
                PDFGenerator.generate_pdf(
                    project,
                    include_images=False,
                    font_family="Arial",
                    font_size=10,
                    hyphenation=False,
                )
                rendered_html = html.call_args.kwargs["string"]

            self.assertIn(f'<html lang="{language}">', rendered_html)
            self.assertIn(".pdf-description p { hyphens: none; }", rendered_html)
            self.assertIn("font-size: 10pt", rendered_html)
            self.assertIn('font-family: "Arial", "Liberation Sans"', rendered_html)

        with patch("projectsheets.utils.HTML") as html:
            html.return_value.write_pdf.return_value = b"%PDF-test"
            PDFGenerator.generate_pdf(
                self._project("de"),
                include_images=False,
                hyphenation=True,
            )
            rendered_html = html.call_args.kwargs["string"]
        self.assertIn(".pdf-description p { hyphens: auto; }", rendered_html)
        self.assertIn("hyphenate-limit-chars: 6 3 3", rendered_html)

    def test_selected_settings_render_a_pdf_with_german_language_and_text(self):
        pdf_content = PDFGenerator.generate_pdf(
            self._project("de"),
            include_images=False,
            font_family="Aptos",
            font_size=16,
            hyphenation=True,
        )

        self.assertTrue(pdf_content.startswith(b"%PDF"))

    def test_available_sizes_and_representative_font_stacks_generate_pdfs(self):
        families = (
            "Aptos",
            "Aptos Display",
            "Aptos Narrow",
            "Arial",
            "Times New Roman",
            "Calibri",
            "Roboto",
            "Inter",
            "Open Sans",
            "Noto Sans",
            "Liberation Sans",
        )
        for family in families:
            with self.subTest(font=family):
                pdf_content = PDFGenerator.generate_pdf(
                    self._project("de"),
                    include_images=False,
                    font_family=family,
                    font_size=10,
                )
                self.assertTrue(pdf_content.startswith(b"%PDF"))

        for size in (9, 10, 12, 16):
            with self.subTest(font_size=size):
                pdf_content = PDFGenerator.generate_pdf(
                    self._project("de"),
                    include_images=False,
                    font_size=size,
                )
                self.assertTrue(pdf_content.startswith(b"%PDF"))
