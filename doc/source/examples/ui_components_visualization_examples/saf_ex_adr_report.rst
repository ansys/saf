.. _saf-ex-adr-report:

Ansys Dynamic Reporting (ADR)
#############################

.. topic:: Objective

  Build an engineering report with serverless Ansys Dynamic Reporting (ADR) from a solution:
  create report items and templates in the backend, display the rendered report in the
  solution UI, and export it as PDF, PowerPoint, and HTML.

  Source code for this example is in the `example solution <https://github.com/ansys/saf/tree/main/examples>`_.

.. warning::

  This example requires an **Ansys Dynamic Reporting installation**. See the
  :ref:`Prerequisites <saf-ex-adr-report-prerequisites>` section for the required installation
  and configuration.

.. note::
  
  Find more information about ADR in the official `ADR User's Guide`_.

  This example uses `PyDynamicReporting`_, make sure you are using the
  version of the documentation corresponding to the version of PyDynamicReporting you use.


.. _PyDynamicReporting: https://dynamicreporting.docs.pyansys.com/version/stable/
.. _ADR User's Guide: https://ansyshelp.ansys.com/public/account/secured?returnURL=%2Fpublic%2FViews%2FSecured%2Fcorp%2Fv271%2Fen%2Fadr_ug%2Fadr_ug.html
.. _ADR item types documentation: https://dynamicreporting.docs.pyansys.com/version/stable/serverless/items.html
.. _ADR templates documentation: https://dynamicreporting.docs.pyansys.com/version/stable/serverless/templates.html
.. _ADR querying documentation: https://dynamicreporting.docs.pyansys.com/version/stable/serverless/querying.html
.. _ADR HTML export documentation: https://dynamicreporting.docs.pyansys.com/version/stable/_autosummary/ansys.dynamicreporting.core.serverless.adr.ADR.export_report_as_html.html
.. _ADR browser-PDF rendering documentation: https://dynamicreporting.docs.pyansys.com/version/1.0.0rc4/_autosummary/ansys.dynamicreporting.core.serverless.adr.ADR.render_report_as_browser_pdf.html
.. _ADR PowerPoint rendering documentation: https://dynamicreporting.docs.pyansys.com/version/stable/_autosummary/ansys.dynamicreporting.core.serverless.adr.ADR.render_report_as_pptx.html
.. _ADR caveats documentation: https://dynamicreporting.docs.pyansys.com/version/stable/serverless/caveats.html


.. _saf-ex-adr-report-feature-highlight:

:material-outlined:`emoji_objects;1.25em;sd-text-primary` Feature highlight
============================================================================

Ansys Dynamic Reporting (ADR) is the Ansys reporting tool. It stores report content as
**items** (text, tables, images, 3D scenes, files, and more) in a database and arranges them
with **templates** to render reports in several formats.

**Serverless ADR** runs inside your Python process: no ADR server needs to be started. It is
available through the ``ansys.dynamicreporting.core.serverless`` module of the
`PyDynamicReporting`_ package.

This example generates a reference report with some common item types
(String, HTML, Table, Tree, Image, Scene, and File), each filled with example content
and in separate sections.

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

When you complete this example and have a working ADR installation, you can expect the
following output in the solution UI:

.. image:: /_static/images/usage_adr_report_output.png
  :alt: ADR example page showing a generated report and its export buttons.
  :width: 100%


.. _saf-ex-adr-report-prerequisites:

:material-outlined:`task;1.25em;sd-text-primary` Prerequisites
=========================================================================

.. note::
    To work with serverless ADR, you need:

    * An **Ansys Dynamic Reporting installation**. The PDF export requires **ADR 2027
      R1** (``v271``) or later.
    * The ``ansys-dynamicreporting-core`` package. Add it to the dependencies of your ``pyproject.toml``:

      .. code-block:: toml

          ansys-dynamicreporting-core = "^1.0.0rc4"

      In this example, we use version ``1.0.0rc4`` because it provides PDF exporting.

.. dropdown:: Point the solution to the ADR installation
  :open:


  Once you have installed ADR, you can point to its installation directory using an environment variable.
  In this example, we explain how to get this environment variable from either the solution's ``.env``
  file or the system environment, depending on the one that is available and valid.

  For example, you can set in your ``.env`` file an ``ADR_INSTALLATION_DIRECTORY`` variable:

  .. code-block:: text
    :caption: .env

      ADR_INSTALLATION_DIRECTORY=C:\Program Files\ANSYS Inc\v271\ADR

  The ``GLOW_PROJECT_FILES_DIRECTORY`` environment variable, set by SAF when the solution runs,
  is used to locate the ADR database next to the project files.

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
    tested on its own before it is wired into a step. More information about business logic
    and best practices in the :ref:`SAF business logic best practices <best_practices_logic>`
    documentation page.

.. key-concept:: Serverless ADR instance

    The ``ADR`` class is a **singleton**. ``ADR.setup()`` configures ADR for the **whole Python
    process** and must only run once. After setup, ``ADR.get_instance()`` returns the same instance
    anywhere in the process. This means that if you have multiple reports in your solution (like
    in the Examples solution), they are using the same ADR instance. Later in this documentation,
    you will see how each report can stay independent through templates and filters.

.. admonition:: Go further
  :class: note

  See the `ADR caveats documentation`_ for process initialization and thread-usage guidance.

.. dropdown:: Check that ADR is available
  :open:

  ``_SOLUTION_ENV_FILE`` resolves to ``Path.cwd() / ".env"``. The example expects the solution to
  run with its root as the working directory; ``dotenv_values`` reads that file without changing
  the process environment. ADR first reads ``ADR_INSTALLATION_DIRECTORY`` from this ``.env`` file.
  If it is unset or points to a path that is not an existing directory, the system environment
  variable is checked next. If neither source defines a value, the availability result says that
  the variable is not set. If values exist but neither path is valid, the error message reports
  the preferred configured value: the non-empty ``.env`` value first, otherwise the system value.

  ``check_adr_availability`` also verifies that ``GLOW_PROJECT_FILES_DIRECTORY`` is set and returns
  a message that the frontend can display before ADR setup is attempted. ``get_adr_paths`` derives
  the database, media, and static directories next to the GLOW project files directory.

  The full module below includes its imports, settings, path resolution, availability checks, and
  error messages:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/adr_settings.py
    :language: python
    :caption: solution/logic/adr_report/adr_settings.py
    :start-at: from dataclasses import dataclass

.. dropdown:: Create and set up the ADR instance
  :open:

  ``get_or_create_adr`` reuses the process singleton after setup or creates and configures it
  with the installation, database, media, and static directories. It creates the media and static
  folders before calling ``setup(collect_static=True)``. A process-wide reentrant lock serializes
  setup and report operations; an existing singleton configured for a different database is kept
  and logged as a warning because ADR cannot be reconfigured within the process.

  The full module includes its imports, lock, setup routine, and configuration warning:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/adr_instance.py
    :language: python
    :caption: solution/logic/adr_report/adr_instance.py
    :start-at: import logging

.. key-concept:: Items, tags, and filters

    An **item** is a piece of report content stored in the ADR database. Each item has a type,
    a name, a content, and **tags**. A **filter** is an ADR query string, such as
    ``A|i_tags|cont|my_tag;``, that selects items by their attributes. Templates and exports use
    filters to choose the items to display.

.. admonition:: Go further
  :class: note

  See the `ADR querying documentation`_ for query methods, filters, and query-string syntax.

.. _saf-ex-adr-report-definition:

.. dropdown:: Define the report sections, tags, and filters
  :open:

  ``report_definition.py`` describes the report in one place: its title, template names, and
  section constants for all items. Each ``ReportSection`` provides the item type, title,
  description, item name, and template name. ``build_project_tag``, ``build_item_tags``, and
  ``build_item_filter`` isolate each project's items so they do not mix in the shared ADR
  database.

  The full module includes all section constants, tags, filters, and the imports used by the file:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_definition.py
    :language: python
    :caption: solution/logic/adr_report/report_definition.py
    :start-at: from dataclasses import dataclass

.. dropdown:: Create the report items
  :open:

  ``report_items.py`` imports the ADR item classes, NumPy, and helpers for HTML escaping,
  formatting, and report definitions. ``ReportItemFiles`` groups the local image, scene, and file
  paths used by file-based items.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :start-at: from dataclasses import dataclass
    :end-at: logger = logging.getLogger(__name__)

  Items are created with ``adr.create_item(<ItemType>, name=..., content=..., tags=...)``. The
  example creates one base item per section, with example content that you can replace with your
  own data. A String item stores plain text:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_string_item

  An HTML item stores HTML content and can include rich markup and MathML equations:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_html_item

  A Table item takes a two-dimensional NumPy array and can be customized with row and column
  labels and a number format:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_table_item

  A Tree item stores hierarchical data:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_tree_item

  File-based items (Image, Scene, and File) take the path of a local file as content, each with different
  accepted formats:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_image_item

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_scene_item

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_file_item

  The file-based inputs are declared in one small dataclass:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: ReportItemFiles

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

  .. admonition:: Go further
    :class: note

    See the `ADR item types documentation`_ for item classes, supported content, and metadata.

.. key-concept:: Templates

    A **template** defines the layout of a report. Templates form a tree: a root template
    contains child templates, and each template displays an HTML header and the items selected by
    its filter. When rendering, the item filter passed to ADR is combined with the filters of the
    templates.

.. admonition:: Go further
  :class: note

  See the `ADR templates documentation`_ for template layouts, properties, and rendering.

.. dropdown:: Create the report templates
  :open:

  The imports below show the ADR layout classes and report definitions used by
  ``report_templates.py``:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_templates.py
    :language: python
    :caption: solution/logic/adr_report/report_templates.py (imports and constants)
    :start-at: import logging
    :end-at: _NO_ITEM_FILTER = "A|i_name|eq|__NonexistentName__;"

  ``create_report_template`` creates a root ``BasicLayout`` template with the report title,
  a table of contents, and one section template per item type. If a step fails, the partially
  created template is deleted.

  By default, in the example, each section displays the example item of its item type. The optional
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

  ``delete_template`` removes a template and its children. The table-of-contents helper creates a
  ``TOCLayout`` child with the report sections marked as TOC items:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_templates.py
    :language: python
    :caption: solution/logic/adr_report/report_templates.py
    :pyobject: delete_template

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_templates.py
    :language: python
    :caption: solution/logic/adr_report/report_templates.py
    :pyobject: _create_table_of_contents_template

  ``create_pptx_report_template`` creates the separate ``PPTXLayout`` template, which refers to
  the input deck and output filename:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_templates.py
    :language: python
    :caption: solution/logic/adr_report/report_templates.py
    :pyobject: create_pptx_report_template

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
    template per format**.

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
      - ❌ Not available
      - ❌ Not available
    * - File
      - ✅ Download link
      - ⚠️ HTML download link
      - ❌ Not available
      - ❌ Not available

  The names of the alternative items are defined next to the template names:

  The item names for these messages are constants in ``report_definition.py``; see the full
  module in :ref:`Define the report sections, tags, and filters <saf-ex-adr-report-definition>`.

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

  The PDF template selects ``create_pdf_html_item`` through the ``html_item_name`` parameter of
  ``create_report_template``:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_pdf_html_item

  The PowerPoint input deck selects ``create_pptx_html_item`` in its placeholder query:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_items.py
    :language: python
    :caption: solution/logic/adr_report/report_items.py
    :pyobject: create_pptx_html_item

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

  A **PowerPoint deck** is a ``.pptx`` presentation used here as ADR's report layout. Each slide
  has named placeholders: regions with a type (text, table, or picture) that ADR fills with
  matching report items. A placeholder name beginning with ``Nexus:query=`` tells ADR which item
  to insert; its placeholder type must match that item. String and HTML use text placeholders,
  Table and Tree use table placeholders, and Image uses picture placeholders. Scene and File use
  text placeholders for the "not available" messages.

  The example generates the deck with ``python-pptx``, adding a title slide and one slide per
  section. The complete ``report_pptx.py`` module includes the imports, placeholder type mapping,
  slide construction, item queries, and replacement of the stored input deck:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_pptx.py
    :language: python
    :caption: solution/logic/adr_report/report_pptx.py
    :start-at: import logging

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

  You can design a deck in PowerPoint and rename the placeholders in the Selection Pane. Their
  names must use ADR's ``Nexus:query=...`` form and their types must match the item being inserted.

  .. admonition:: Go further
    :class: note

    See the `ADR PowerPoint rendering documentation`_ for rendering details and supported templates.

.. dropdown:: Render and export the report
  :open:

  ``render_report_html`` renders the page template as an HTML string, which is displayed in the
  solution UI. The other functions export the report with their dedicated template and return the
  content of the exported file as bytes, ready to be stored with BDM.

  The imports and constants identify the templates and temporary HTML filename used by the
  export functions:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_exports.py
    :language: python
    :caption: solution/logic/adr_report/report_exports.py (imports and constants)
    :start-at: import io
    :end-at: HTML_EXPORT_FILE_NAME = "adr_reference_report.html"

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

  .. admonition:: Go further
    :class: note

    See the `ADR HTML export documentation`_ for the standalone HTML export API.

  ``export_report_pptx`` calls ADR's ``render_report_as_pptx`` method, which returns the deck as
  bytes. This is the method used here because the bytes can be stored directly with BDM; the
  disk-writing ``export_report_as_pptx`` method is not used by this implementation.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_exports.py
    :language: python
    :caption: solution/logic/adr_report/report_exports.py
    :pyobject: export_report_pptx

  The PDF export uses the version-specific ``render_report_as_browser_pdf`` method, which renders
  the PDF template with the headless browser shipped with ADR. Its error handling wraps the
  Windows debug-mode subprocess failure with a targeted diagnostic and lets other exceptions
  propagate to the step's error handling.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_exports.py
    :language: python
    :caption: solution/logic/adr_report/report_exports.py
    :pyobject: export_report_pdf

  The detector checks the exception chain for ``NotImplementedError`` only on Windows when
  ``GLOW_DEBUG`` is enabled:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_exports.py
    :language: python
    :caption: solution/logic/adr_report/report_exports.py
    :pyobject: _is_windows_debug_subprocess_error


  .. admonition:: Go further
    :class: note

    See the `ADR browser-PDF rendering documentation`_ for the version-specific method used here.

.. _saf-ex-adr-report-asset-routes:

.. dropdown:: Serve the ADR media and static files
  :open:

  The rendered report references its media and static files with the ``/media/`` and
  ``/static_assets/`` URLs. These Flask routes serve the report's media files and ADR's collected
  CSS, JavaScript, and font assets from the Dash application server.

  The imports and route patterns are defined in ``report_routes.py``:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_routes.py
    :language: python
    :caption: solution/logic/adr_report/report_routes.py (imports)
    :start-at: import logging
    :end-at: logger = logging.getLogger(__name__)

  The URL rules are built from the prefixes configured by ADR:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_routes.py
    :language: python
    :caption: solution/logic/adr_report/report_routes.py
    :start-at: _MEDIA_RULE = f"{MEDIA_URL}<path:filename>"
    :end-at: _STATIC_RULE = f"{STATIC_URL}<path:filename>"

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_routes.py
    :language: python
    :caption: solution/logic/adr_report/report_routes.py
    :pyobject: serve_report_media_file

  ``serve_report_static_file`` serves ADR's collected CSS, JavaScript, and font assets:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_routes.py
    :language: python
    :caption: solution/logic/adr_report/report_routes.py
    :pyobject: serve_report_static_file

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/logic/adr_report/report_routes.py
    :language: python
    :caption: solution/logic/adr_report/report_routes.py
    :pyobject: register_report_asset_routes

  The registration keeps any existing route rather than registering a duplicate. If ADR is not
  configured when a media or static URL is requested, the serving functions return a 404 response.
  Register these routes when creating the Dash application; see :ref:`Frontend
  <saf-ex-adr-report-frontend>`.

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

  The imports below connect the step to ADR's API, GLOW transactions and BDM, and the logic
  modules that create and export the report:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py (imports)
    :start-at: import logging
    :end-at: logger = logging.getLogger(__name__)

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

  The method-asset paths are constants relative to the solution's ``method_assets`` directory:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :lines: 53-55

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

  ``_get_report_item_files`` gathers the three local inputs. ``_get_asset_path`` resolves each
  path relative to ``method_assets`` by obtaining its asset handle and asking the storage scope
  for a cached local file:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :pyobject: AdrStep._get_report_item_files

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :pyobject: AdrStep._get_asset_path

  ``_render_report`` stores the HTML string in the page field. Its exceptions, like content,
  HTML-archive, or PowerPoint failures, are logged and re-raised with a contextual message so
  that the ``generate_report`` transaction fails explicitly:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :pyobject: AdrStep._render_report

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :pyobject: AdrStep._export_html_archive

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

  These files are available in the
  `example solution's method_assets folder on GitHub <https://github.com/ansys/saf/tree/main/examples/src/saf/solutions/examples/solution/method_assets>`_.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/solution/steps/adr_step.py
    :language: python
    :caption: solution/steps/adr_step.py
    :lines: 53-55

  A transaction method gets an **asset handle** using the path relative to ``method_assets``,
  and resolves it to a **local path** that ADR can read:

.. dropdown:: Register the step
  :open:

  Add the step to the steps of the solution in ``solution/definition.py``:

  .. code-block:: python
    :caption: solution/definition.py

      from ansys.saf.glow.solution import Solution, StepsModel
      from saf.solutions.examples.solution.steps.adr_step import AdrStep


      class Steps(StepsModel):
          ...
          adr_step: AdrStep


.. _saf-ex-adr-report-frontend:

:material-outlined:`web;1.25em;sd-text-primary` Frontend
----------------------------------------------------------

Expose the solution definition in the UI.

.. _saf-ex-adr-report-frontend-asset-routes:

.. dropdown:: Register the ADR asset routes
  :open:

  The route implementations are documented in :ref:`the Logic section
  <saf-ex-adr-report-asset-routes>`. Register them when the Dash application is created:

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
    :lines: 38-48

  The page's download filenames and iframe link-handling script are also defined at module level:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :start-at: PDF_FILE_NAME = "adr_reference_report.pdf"
    :end-at: # ------------------------------------------------------------------------------------------------ #

.. dropdown:: Keep page state and failures explicit
  :open:

  These ``ui/pages/adr_page.py`` helpers coordinate page state, notification text, and file
  downloads. The imports are shown here once; the layout and callbacks below show how the page
  uses them.

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py (imports)
    :start-at: import logging
    :end-at: logger = logging.getLogger(__name__)

  ``_is_report_generated`` checks the GLOW method status. Export buttons are enabled only when
  generation completed and the corresponding BDM file handle exists:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _is_report_generated

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _get_export_buttons_disabled

  ``_get_error_details`` first reads the failed transaction's exception message. If state lookup
  itself fails, it logs that failure and falls back to the caught exception or an explicit
  ``Unknown error.`` message. ``_notification`` creates the structured Dash notification:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _get_error_details

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _notification

  ``_download_export`` verifies the report and export handle, reads the BDM file, and sends its
  bytes to the browser. An unavailable export produces an orange notification; a read or send
  failure is logged and shown as a red notification with the error details:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _download_export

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

  The layout uses small helpers for export buttons, empty and failed report states, and alerts for
  startup or unavailable ADR:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _export_button

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _report_empty_state

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _report_failed_state

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _adr_starting_alert

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: _adr_not_available_alert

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
  logs if no message was saved. On Windows, PDF export can fail in debug-mode due to a subprocess error.
  In that case, a notification recommends retrying without ``saf run --debug``. A failure during report
  creation, HTML export, or PowerPointexport fails the transaction; a red alert shows the transaction
  error details and a red notification reports the failure.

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

  The PDF, PowerPoint, and HTML callbacks all delegate to this helper:

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: export_report_pdf

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: export_report_pptx

  .. literalinclude:: ../../../../examples/src/saf/solutions/examples/ui/pages/adr_page.py
    :language: python
    :caption: ui/pages/adr_page.py
    :pyobject: export_report_html

  Now that your implementation is complete, continue to the :ref:`saf-ex-adr-report-testing` section.


.. _saf-ex-adr-report-testing:

:octicon:`verified;1em;sd-text-primary` Testing
==================================================

Finally, test your implementation to confirm it works as expected.

Run the solution and compare your results with the results shown in the
:ref:`Feature highlight <saf-ex-adr-report-feature-highlight>` section.
