.. _saf-ex-adr-report:

Ansys Dynamic Reporting (ADR)
#############################

.. topic:: Objective

  Build an engineering report with serverless Ansys Dynamic Reporting (ADR) from a solution:
  create report items and templates in the backend, display the rendered report in the
  solution UI, and export it as PDF, PowerPoint, and HTML.

  Source code for this example is in the `example solution <https://github.com/ansys/saf/tree/main/examples>`_.

.. warning::

  This example requires an **Ansys Dynamic Reporting installation**. To install ADR, see the
  `ADR installation documentation`_. Then, point the solution to the installation as described in
  the :ref:`Prerequisites <saf-ex-adr-report-prerequisites>` section.

.. TODO: Replace the targets of the following links with the ADR documentation pages.

.. _ADR installation documentation: https://dynamicreporting.docs.pyansys.com/
.. _ADR documentation: https://dynamicreporting.docs.pyansys.com/
.. _ADR item types documentation: https://dynamicreporting.docs.pyansys.com/
.. _ADR templates documentation: https://dynamicreporting.docs.pyansys.com/
.. _ADR filters documentation: https://dynamicreporting.docs.pyansys.com/
.. _ADR exports documentation: https://dynamicreporting.docs.pyansys.com/
.. _ADR PowerPoint export documentation: https://dynamicreporting.docs.pyansys.com/
.. _ADR caveats documentation: https://dynamicreporting.docs.pyansys.com/


.. _saf-ex-adr-report-feature-highlight:

:material-outlined:`emoji_objects;1.25em;sd-text-primary` Feature highlight
============================================================================

Ansys Dynamic Reporting (ADR) is the Ansys reporting tool. It stores report content as
**items** (text, tables, images, 3D scenes, files, and more) in a database and arranges them
with **templates** to render reports in several formats.

**Serverless ADR** runs inside your Python process: no ADR server needs to be started. It is
available through the ``ansys.dynamicreporting.core.serverless`` module of the
`PyDynamicReporting <https://dynamicreporting.docs.pyansys.com/>`_ package.

This example generates a reference report with one section per common ADR item type
(String, HTML, Table, Tree, Image, Scene, and File), each filled with example content.

In this example, you learn how to:

- :material-outlined:`settings;1.25em;saf-objective-icon` Configure and set up a
  **serverless ADR instance** once per process, and reuse it in **transaction methods**.
- :material-outlined:`data_object;1.25em;saf-objective-icon` Create ADR **items** and tag
  them so that each project only sees its own items.
- :material-outlined:`account_tree;1.25em;saf-objective-icon` Arrange the items in a report
  with ADR **templates** and **filters**.
- :material-outlined:`tune;1.25em;saf-objective-icon` Adapt the report content to each
  **export format**, since not every item is supported by every export.
- :material-outlined:`picture_as_pdf;1.25em;saf-objective-icon` Render the report as HTML and
  export it as **PDF**, **PowerPoint**, and **HTML** (ZIP archive), stored with BDM.
- :material-outlined:`web;1.25em;saf-objective-icon` Display the rendered report in an
  iframe and serve its media and static files from the Dash server.
- :material-outlined:`bolt;1.25em;saf-objective-icon` Wire **callbacks** to generate the
  report and download the exported files.

When you complete this example, you can expect the following output in the solution UI:

.. TODO: Add a screenshot of the ADR page with a generated report, for example:

   .. _saf-ex-adr-report-output-1:

   .. image:: /_static/images/usage_adr_report_output.png
     :width: 100%


.. _saf-ex-adr-report-prerequisites:

:material-outlined:`task;1.25em;sd-text-primary` Prerequisites
=========================================================================

.. note::
    To work with serverless ADR, you need:

    * An **Ansys Dynamic Reporting installation**. For more information, see the
      `ADR installation documentation`_. The PDF export uses the headless browser shipped
      with ADR, which requires ADR 2027 R1 (``v271``) or later.
    * The ``ansys-dynamicreporting-core`` package. Add it to the dependencies of your ``pyproject.toml``:

      .. code-block:: toml

          ansys-dynamicreporting-core = "^1.0.0rc4"

.. dropdown:: Point the solution to the ADR installation
  :open:

  Set the ``ADR_INSTALLATION_DIRECTORY`` environment variable to the ADR installation directory,
  either in the solution's ``.env`` file or in the system environment. ADR first uses the value
  from ``.env`` if it points to an existing directory. If that value is missing or invalid, ADR
  checks the system environment variable. If neither value points to an existing directory, ADR
  reports that the variable is not set when neither source defines it, or that the configured
  installation directory does not exist when a value is present:

  .. code-block:: text
    :caption: .env

      ADR_INSTALLATION_DIRECTORY=C:\Program Files\ANSYS Inc\v271\ADR

  The ``GLOW_PROJECT_FILES_DIRECTORY`` environment variable, set by SAF when the solution runs,
  is used to locate the ADR database next to the project files.

For more information, see the `ADR documentation`_.


.. _saf-ex-adr-report-solution:

:octicon:`code-square;1em;sd-text-primary` Coding
======================================================

To generate, display, and export an ADR report from a solution, work through the following
sequence of sections.


.. _saf-ex-adr-report-logic:

:material-outlined:`functions;1.25em;sd-text-primary` Logic
------------------------------------------------------------

Write the business logic. All the ADR code of the example is grouped in the
``solution/logic/adr_report`` folder:

.. code-block:: text

    examples/src/saf/solutions/examples/solution/
    └── logic/
        └── adr_report/
            ├── adr_settings.py        # ADR configuration and availability check
            ├── adr_instance.py        # Creation and setup of the serverless ADR instance
            ├── report_definition.py   # Names, tags, sections, and filters of the report
            ├── report_items.py        # Creation of the report items
            ├── report_templates.py    # Creation of the report templates
            ├── report_pptx.py         # Input PowerPoint deck of the PowerPoint export
            ├── report_exports.py      # HTML rendering and PDF, PowerPoint, HTML exports
            └── report_routes.py       # Dash routes serving the ADR media and static files

.. key-concept:: Business logic

    Business logic is plain Python: it has no dependency on SAF and can be developed and
    tested on its own before it is wired into a step.

.. key-concept:: Serverless ADR instance

    The ``ADR`` class is a **singleton**. ``ADR.setup()`` configures ADR for the **whole Python
    process** and must only run once. After setup, ``ADR.get_instance()`` returns the same instance
    anywhere in the process. For more information, see the `ADR caveats documentation`_.

.. dropdown:: Check that ADR is available
  :open:

  ``check_adr_availability`` verifies that ``ADR_INSTALLATION_DIRECTORY`` points to an existing
  directory and that ``GLOW_PROJECT_FILES_DIRECTORY`` is set. It returns a message that the
  frontend displays when ADR is not available, instead of failing later during setup.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/adr_settings.py
    :language: python
    :caption: solution/logic/adr_report/adr_settings.py
    :pyobject: check_adr_availability

  ``get_adr_paths`` then derives the directories used by ADR. The database, media, and static
  directories are created next to the GLOW project files directory.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/adr_settings.py
    :language: python
    :caption: solution/logic/adr_report/adr_settings.py
    :pyobject: get_adr_paths

  The rendered report references its media files (images, scenes, files) and static files
  (CSS, JavaScript, fonts) with URL prefixes. They are passed to ADR at setup and reused by the
  frontend to serve these files:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/adr_settings.py
    :language: python
    :caption: solution/logic/adr_report/adr_settings.py
    :lines: 41-45

.. dropdown:: Create and set up the ADR instance
  :open:

  ``get_or_create_adr`` returns the ADR instance of the process if it is already set up.
  Otherwise, it creates the instance with the installation, database, media, and static
  directories, and calls ``setup(collect_static=True)`` to copy the static files needed to
  render reports.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/adr_instance.py
    :language: python
    :caption: solution/logic/adr_report/adr_instance.py
    :pyobject: get_or_create_adr

  A process-wide lock serializes the ADR setup and operations. ADR recommends running
  database writes, report rendering, and exports one at a time.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/adr_instance.py
    :language: python
    :caption: solution/logic/adr_report/adr_instance.py
    :lines: 32-37

.. key-concept:: Items, tags, and filters

    An **item** is a piece of report content stored in the ADR database. Each item has a type,
    a name, a content, and **tags**. A **filter** is an ADR query string, such as
    ``A|i_tags|cont|my_tag;``, that selects items by their attributes. Templates and exports use
    filters to choose the items to display. For more information, see the
    `ADR filters documentation`_.

.. dropdown:: Define the report sections, tags, and filters
  :open:

  ``report_definition.py`` describes the report in one place: its title, its template names, and
  one ``ReportSection`` per item type. Each section derives the name of its example item and of
  its template.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_definition.py
    :language: python
    :caption: solution/logic/adr_report/report_definition.py
    :pyobject: ReportSection

  Every item of the report is tagged with the report tag and a project tag, so that the items of
  different projects, stored in the same ADR database, never mix. The item filter selects the
  items carrying both tags:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_definition.py
    :language: python
    :caption: solution/logic/adr_report/report_definition.py
    :pyobject: build_project_tag

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_definition.py
    :language: python
    :caption: solution/logic/adr_report/report_definition.py
    :pyobject: build_item_tags

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_definition.py
    :language: python
    :caption: solution/logic/adr_report/report_definition.py
    :pyobject: build_item_filter

.. dropdown:: Create the report items
  :open:

  Items are created with ``adr.create_item(<ItemType>, name=..., content=..., tags=...)``. The
  example creates one item per section, with example content that you replace with your own
  data. For instance, a String item only needs a text, while a Table item takes a NumPy array and
  can then be customized with row and column labels and a number format:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_string_item

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_table_item

  File-based items (Image, Scene, and File) take the path of a local file as content:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_scene_item

  ``create_report_items`` creates all the items of a project, including the export-specific
  items described in :ref:`Export formats <saf-ex-adr-report-export-formats>`. ``delete_report_items`` deletes
  them, together with their media files, before a new generation:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_report_items

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: delete_report_items

  For the complete list of item types and their options, see the `ADR item types documentation`_.

.. key-concept:: Templates

    A **template** defines the layout of a report. Templates form a tree: a root template
    contains child templates, and each template displays an HTML header and the items selected by
    its filter. When rendering, the item filter passed to ADR is combined with the filters of the
    templates. For more information, see the `ADR templates documentation`_.

.. dropdown:: Create the report templates
  :open:

  ``create_report_template`` creates a root ``BasicLayout`` template with the report title,
  a table of contents, and one section template per item type. If a step fails, the partially
  created template is deleted.

  By default, each section displays the example item of its item type. The optional
  ``html_item_name``, ``scene_item_name``, and ``file_item_name`` parameters replace the item
  displayed in the HTML, Scene, and File sections. This lets the same function build a version of
  the report for each export format, as described in :ref:`Export formats <saf-ex-adr-report-export-formats>`.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_templates.py
    :language: python
    :caption: solution/logic/adr_report/report_templates.py
    :pyobject: create_report_template

  Each section is a ``PanelLayout`` template. Its HTML header shows the section title and the
  description of the item type. Its filter selects the item to display by name, and its
  ``TOCItem`` property adds it to the table of contents.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_templates.py
    :language: python
    :caption: solution/logic/adr_report/report_templates.py
    :pyobject: create_section_template

  The templates are shared by all projects. ``recreate_report_templates`` deletes and recreates
  them at every generation, so that they always match the code. It creates four root templates:

  * ``adr-reference-report``: the report displayed in the solution UI.
  * ``adr-reference-report-html-archive``: the report exported as HTML (ZIP archive).
  * ``adr-reference-report-pdf``: the report exported as PDF.
  * ``adr-reference-pptx-report``: the report exported as PowerPoint.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_templates.py
    :language: python
    :caption: solution/logic/adr_report/report_templates.py
    :pyobject: recreate_report_templates


.. _saf-ex-adr-report-export-formats:

.. key-concept:: Export formats

    ADR renders the same items differently depending on the output format. Interactive content,
    such as 3D scenes and file downloads, can't be represented in a PDF document or a PowerPoint
    presentation, and each format supports a different subset of HTML. To export a clean report in
    every format, the example creates **alternative items** and selects them with a **dedicated
    template per format**. For more information, see the `ADR exports documentation`_.

.. dropdown:: Adapt the report to each export format
  :open:

  The following table shows what each section of the report displays in each format:

  .. list-table:: Report content by export format
    :header-rows: 1
    :widths: 14 22 22 21 21

    * - Section
      - Page (HTML)
      - HTML (ZIP archive)
      - PDF
      - PowerPoint
    * - String
      - ✅
      - ✅
      - ✅
      - ✅
    * - HTML
      - ✅ MathML equations
      - ✅ MathML equations
      - ⚠️ Static equations
      - ⚠️ Compact slide text
    * - Table
      - ✅
      - ✅
      - ✅
      - ✅
    * - Tree
      - ✅
      - ✅
      - ✅
      - ✅
    * - Image
      - ✅
      - ✅
      - ✅
      - ✅
    * - Scene
      - ✅ Interactive 3D
      - ✅ Interactive 3D
      - ❌ "Not available" message
      - ❌ "Not available" message
    * - File
      - ✅ Download link
      - ⚠️ HTML download link
      - ❌ "Not available" message
      - ❌ "Not available" message

  The names of the alternative items are defined next to the template names:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_definition.py
    :language: python
    :caption: solution/logic/adr_report/report_definition.py
    :lines: 45-64

.. dropdown:: Split the HTML item by export format
  :open:

  The HTML section shows rich text with equations. A single HTML item can't render well in every
  format, so the example creates three HTML items with the same text:

  * ``create_html_item``: the item displayed in the page and in the HTML archive. It uses
    headings, lists, emphasized text, and **MathML** equations.
  * ``create_pdf_html_item``: the item displayed in the PDF export. It writes the equations with
    static ``<var>`` and ``<sup>`` markup, because MathML makes the PDF rendering time out
    while ADR waits for the equations to be typeset.
  * ``create_pptx_html_item``: the item displayed in the PowerPoint export. ADR only supports a
    restricted set of HTML tags in PowerPoint (``<h1>`` to ``<h6>``, ``<a>``, and ``<br>``, not
    nested), so the item uses compact text with line breaks and plain-text equations.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_pptx_html_item

  The PDF template selects ``create_pdf_html_item`` through the ``html_item_name`` parameter of
  ``create_report_template``, and the PowerPoint input deck selects ``create_pptx_html_item``
  in its placeholder query.

.. dropdown:: Replace the items not available in an export
  :open:

  The Scene item is an interactive 3D viewer, and the File item is a download link. Neither can
  be displayed in a PDF document or a PowerPoint presentation. Instead of leaving the section
  empty, the example creates a short HTML message for each unavailable item and format:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_export_unavailable_item

  The PDF template displays these messages in the Scene and File sections through the
  ``scene_item_name`` and ``file_item_name`` parameters of ``create_report_template``. The
  PowerPoint input deck displays them in text placeholders.

.. dropdown:: Add a file download to the HTML export
  :open:

  ADR omits File items from the HTML export, so the File section of the archive would be empty.
  The example replaces the File item with an HTML item containing a download link to the payload
  of the File item. The link uses the ADR media URL of the payload, like the other media of the
  report, and its ``download`` attribute keeps the original file name.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_html_file_download_item

  The HTML archive template displays this link in the File section through the
  ``file_item_name`` parameter of ``create_report_template``.

.. dropdown:: Prepare the PowerPoint export
  :open:

  ADR builds PowerPoint reports from an **input deck**. Every placeholder of the deck whose name
  starts with ``Nexus:query=`` is filled with the items selected by the query that follows. The
  type of the placeholder must match the item type: text placeholders for String and HTML
  items, table placeholders for Table and Tree items, and picture placeholders for Image items.
  The Scene and File sections use text placeholders to display their "not available" messages.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_pptx.py
    :language: python
    :caption: solution/logic/adr_report/report_pptx.py
    :lines: 59-75

  The example generates the deck with ``python-pptx``, with one slide per section.
  ``_fill_section_slide`` sets the type of the content placeholder and names it with the query
  selecting the item of the section.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_pptx.py
    :language: python
    :caption: solution/logic/adr_report/report_pptx.py
    :pyobject: _fill_section_slide

  Placeholder parameters can follow the query, separated by ``&``. For the HTML section, the
  ``lines`` parameter sets the **maximum number of lines per slide**. When the item is longer, ADR
  continues it on additional slides. Change ``_HTML_LINES_PER_SLIDE`` to fit more or less text on
  each slide. Table items accept similar ``rows`` and ``cols`` parameters.

  The deck is stored in the ADR database as a File item, and referenced by a ``PPTXLayout``
  template. The ``html_font_scale`` property scales down the font of the HTML items so that their
  text fits the slides:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_templates.py
    :language: python
    :caption: solution/logic/adr_report/report_templates.py
    :pyobject: create_pptx_report_template

  .. tip::
    You can also design your own deck in PowerPoint and rename its placeholders in the selection pane.

  For more information, see the `ADR PowerPoint export documentation`_.

.. dropdown:: Render and export the report
  :open:

  ``render_report_html`` renders the page template as an HTML string, which is displayed in the
  solution UI. The other functions export the report with their dedicated template and return the
  content of the exported file as bytes, ready to be stored with BDM.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_exports.py
    :language: python
    :caption: solution/logic/adr_report/report_exports.py
    :pyobject: render_report_html

  The HTML export writes an HTML file next to the folders holding its media and static files.
  The whole folder is zipped so that the report can be opened offline:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_exports.py
    :language: python
    :caption: solution/logic/adr_report/report_exports.py
    :pyobject: export_report_html_archive

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_exports.py
    :language: python
    :caption: solution/logic/adr_report/report_exports.py
    :pyobject: export_report_pptx

  The PDF export uses ``render_report_as_browser_pdf``, which renders the PDF template with the
  headless browser shipped with ADR.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_exports.py
    :language: python
    :caption: solution/logic/adr_report/report_exports.py
    :pyobject: export_report_pdf

  .. warning::
    On Windows, a headless-browser subprocess failure in debug mode is reported with a targeted
    error asking you to retry without ``saf run --debug``. Other PDF export errors are passed
    through unchanged. The step handles either error as an unavailable PDF export, so a PDF
    failure alone does not fail report generation.


.. _saf-ex-adr-report-backend:

:material-outlined:`dns;1.25em;sd-text-primary` Backend
---------------------------------------------------------

Create the solution definition.

.. key-concept:: Transaction method

    A **transaction method** is the only place where step fields are read and written. Any
    method that touches a field must be decorated with ``@transaction``, which declares the
    fields it downloads (reads) and uploads (writes) through its ``StepSpec``.

.. dropdown:: Define the step fields
  :open:

  The step stores:

  * ``project_tag``: the tag selecting the items of the current project, set by the frontend.
  * ``report_html_content``: the rendered report, displayed in the solution UI.
  * ``report_pdf_error``: the PDF export error, displayed when the report is generated with limited exports.
  * ``report_pdf``, ``report_pptx``, and ``report_html_archive``: the exported files, stored as
    ``EntityHandle`` fields with BDM.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :lines: 61-71
    :dedent:

.. important::

  The transaction methods of this step are **regular** transactions, not long-running ones,
  on purpose. Serverless ADR is set up once per process, and regular transactions all run in
  the GLOW API process, where the ADR instance is kept.

.. dropdown:: Set up ADR
  :open:

  The ``initialize_adr`` transaction checks that ADR is available and sets up the ADR instance
  of the process. It raises an error with an explicit message if ADR is not available.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :pyobject: AdrStep.initialize_adr

.. dropdown:: Generate the report
  :open:

  The ``generate_report`` transaction downloads ``project_tag`` and uploads the rendered report
  and the exported files. While holding the ADR lock, it:

  #. Replaces the items of the project, and recreates the input deck and the templates.
  #. Renders the report as HTML.
  #. Exports the report as HTML (ZIP archive), PowerPoint, and PDF.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :pyobject: AdrStep.generate_report

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :pyobject: AdrStep._create_report_content

  Each export is stored with BDM using ``self.storage_scope.store_stream``, and the returned
  handle is saved in the corresponding step field:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :pyobject: AdrStep._export_pptx

  The PDF export depends on the headless browser of the ADR installation. If it fails,
  ``_export_pdf`` logs a warning with the exception and traceback, stores the error message in
  ``report_pdf_error``, and leaves ``report_pdf`` empty instead of failing the whole transaction.
  The report remains available in the other formats, and the frontend includes the error details
  in its limited-exports notification.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :pyobject: AdrStep._export_pdf

.. dropdown:: Add the report files as method assets
  :open:

  The files used by the Image, Scene, and File items are stored as method assets in the
  solution's ``method_assets`` directory. The image is shared with the Beam Bending example, and
  the scene is a ``.scdocx`` geometry produced by the Geometry product instance manager:

  .. code-block:: text

      examples/src/saf/solutions/examples/solution/
      └── method_assets/
          ├── beam_model.png
          └── adr_report/
              ├── adr_example_file.txt
              └── geometry_service_slot.scdocx

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :lines: 53-55

  A transaction method gets an **asset handle** using the path relative to ``method_assets``,
  and resolves it to a **local path** that ADR can read:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :pyobject: AdrStep._get_asset_path

.. dropdown:: Register the step
  :open:

  Add the step to the steps of the solution in ``solution/definition.py``:

  .. code-block:: python
    :caption: solution/definition.py

      from saf.solutions.examples.solution.steps.adr_step import AdrStep


      class Steps(StepsModel):
          ...
          adr_step: AdrStep


.. _saf-ex-adr-report-frontend:

:material-outlined:`web;1.25em;sd-text-primary` Frontend
----------------------------------------------------------

Expose the solution definition in the UI.

.. dropdown:: Serve the ADR media and static files
  :open:

  The rendered report references its media and static files with the ``/media/`` and
  ``/static_assets/`` URLs. Register routes serving these files on the Dash server:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_routes.py
    :language: python
    :caption: solution/logic/adr_report/report_routes.py
    :pyobject: serve_report_media_file

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_routes.py
    :language: python
    :caption: solution/logic/adr_report/report_routes.py
    :pyobject: register_report_asset_routes

  Call ``register_report_asset_routes`` when the Dash application is created:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/app.py
    :language: python
    :caption: ui/app.py
    :lines: 74-76

.. dropdown:: Register the page
  :open:

  The page is a Dash page registered with a project-scoped path:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :lines: 41-48

.. dropdown:: Define the page layout
  :open:

  The layout contains:

  * A warning reminding that an ADR installation is required.
  * An alert showing whether ADR is starting or not available.
  * A **Generate Report** button, disabled until ADR is set up.
  * **Export PDF**, **Export PowerPoint**, and **Export HTML (ZIP)** buttons, disabled until the
    report is generated, with their ``dcc.Download`` components.
  * The report area, showing the rendered report or an empty state.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: layout

.. dropdown:: Display the report in an iframe
  :open:

  The rendered report is a complete HTML document. It is displayed in an ``html.Iframe`` through
  its ``srcDoc`` property, so that its styles and scripts don't interfere with the page. A small
  script is added to the report: links to ADR media files are downloaded, and other links open in
  a new tab, so that the report stays displayed.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _report_iframe

.. key-concept:: Callback

    A **callback** is a Dash-decorated function that fires in response to a UI event. In a SAF
    solution, callbacks reach the backend through ``project.steps.<step_name>``, read or write
    fields, and invoke transaction methods. No manual HTTP calls are needed.

.. dropdown:: Set up ADR when the page opens
  :open:

  ``initialize_adr_page`` runs when the page opens. It checks that ADR is available, sets the
  project tag, and calls the ``initialize_adr`` transaction. Once ADR is set up, it enables the
  **Generate Report** button and restores the last generated report and the available exports. If
  ADR is unavailable or setup fails, a red alert displays the available error details and keeps
  report generation and exports disabled.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: initialize_adr_page

.. dropdown:: Generate the report
  :open:

  ``generate_report`` calls the ``generate_report`` transaction. On success, it displays the
  report in the iframe and enables the exports that were produced. If the PDF export failed, the
  **Export PDF** button stays disabled and an orange notification explains that the report was
  generated with limited exports. It includes the PDF error message, or directs the user to the
  logs if no message was saved. On Windows, the debug-mode subprocess error recommends retrying
  without ``saf run --debug``. A failure during report creation, HTML export, or PowerPoint
  export fails the transaction; a red alert shows the transaction error details and a red
  notification reports the failure.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: generate_report

.. dropdown:: Download the exported files
  :open:

  Each export button has its own callback. They all use ``_download_export``, which gets the
  exported file from BDM with ``project.storage_scope.get_cached`` and sends it to the browser
  with ``dcc.send_bytes``. If an export is unavailable, the page shows an orange notification. If
  reading or sending an available export fails, the error is logged and a red notification
  includes the failure details.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _download_export

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: export_report_pdf

  Now that your implementation is complete, continue to the :ref:`saf-ex-adr-report-testing` section.


.. _saf-ex-adr-report-testing:

:octicon:`verified;1em;sd-text-primary` Testing
==================================================

Finally, test your implementation to confirm it works as expected.

Run the solution and compare your results with the results shown in the
:ref:`Feature highlight <saf-ex-adr-report-feature-highlight>` section.
