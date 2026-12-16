.. _ug-deployment-migration:

Migrate container deployments
#############################

Use this page when a solution already has container files from an earlier SAF CLI layout, or when you are moving
between single-container and multi-container Compose setups.

``saf new`` no longer creates a ``deployments/`` directory. New container work starts with
:ref:`ug-add-deployment`, which defaults to **single-container**. Multi-container remains supported when the API and
the UI should run in separate containers. See :ref:`ug-deployment-topology-choice`.

Overview
========

The current SAF CLI layout keeps one shared ``deployments/Dockerfile`` for both topologies. Each deployment folder
(``standalone/``, ``standalone-with-hps/``, ``external/``, and ``distributed-deployment-template/``) contains a
``compose.yaml`` file for the topology you selected with ``saf add-deployment``.

.. list-table:: Deployment type and Compose layout
   :header-rows: 1
   :widths: 35 35 30

   * - Deployment type
     - Typical Compose services
     - :envvar:`GLOW_DEPLOYMENT` in generated Compose
   * - Single-container
     - One ``app`` service (API and UI in one container)
     - ``SingleContainer``
   * - Multi-container
     - Separate ``api`` and ``ui`` services when a UI is configured
     - ``DockerCompose`` (deprecated; read as ``MultiContainer``; see :ref:`environment_variables`)

``saf add-deployment`` does not change ``pyproject.toml`` or ``uv.lock``. For HPS deployments, add the
``core-hps`` extra in ``pyproject.toml`` or use the ``EXTRAS`` build argument described in
:ref:`ug-run-docker-compose` under platform-specific dependencies configuration.

Recommended path: ``saf add-deployment``
==========================================

For most teams, refreshing files from the CLI is the simplest migration:

#. For single-container, ``uv.lock`` must have ``ansys-saf-glow-engine`` 2.6.0 or newer. If it has an older version,
   run this command from the solution root directory:

   .. code-block:: bash

      uv lock --upgrade-package ansys-saf-sdk

#. From the solution root directory, run ``saf add-deployment`` and choose the topology you need. Use
   ``--type single-container`` or ``--type multi-container`` to skip the prompt.

#. For each file under ``deployments/``, read the status the command prints:

   - ``created`` — new file from the template.
   - ``unchanged`` — already matches the template.
   - ``replaced`` — your file was renamed with a ``.bak`` suffix and the template was written in its place.

   On a solution scaffolded before ``saf add-deployment`` existed, expect ``replaced`` for ``Dockerfile`` and for each
   ``compose.yaml``, even if you never edited them. The templates changed.

#. Merge any custom settings from ``.bak`` files into the new files, then remove the ``.bak`` files when you are done.

If a ``.bak`` file already exists for a path the command would replace, the command changes nothing until you move or
delete that backup.

Manual updates
==============

Update these areas when you edit Compose files by hand or when you merge template changes from ``.bak`` files.

``deployments/Dockerfile``
--------------------------

Use one ``deployments/Dockerfile`` for both topologies. The SAF CLI template builds ``solution_app``,
``solution_api``, and ``solution_ui`` targets from that file. External deployments and the generated
``build-image.yml`` workflow expect images built from that file.

Build workflow
--------------

The solution's ``.github/workflows/build-image.yml`` must build the ``solution_app`` target, because the single-container
``external/`` deployment loads ``<APP_NAME>-app``. A solution scaffolded before this change builds only the ``solution_api``
and ``solution_ui`` targets, so update the workflow:

- Add a ``Build app image`` step after ``Build UI image``. Set ``target: solution_app`` and set ``tags`` to
  ``<APP_NAME>-app:<IMAGE_TAG>``.
- Add ``"${APP_NAME}-app:${IMAGE_TAG}"`` to the ``docker save`` command.

Compose service names
---------------------

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Deployment type
     - Service names and images
   * - Single-container
     - One service (for example ``app``) running the ``solution_app`` image target. External deployments use
       ``<APP_NAME>-app:<APP_IMAGE_VERSION>``.
   * - Multi-container
     - An ``api`` service for the API image target and, when the solution has a UI, a ``ui`` service for the UI image
       target. External deployments use ``<APP_NAME>-api:<APP_IMAGE_VERSION>`` and ``<APP_NAME>-ui:<APP_IMAGE_VERSION>``.

Align ``APP_NAME`` and ``APP_IMAGE_VERSION`` in ``deployments/external/.env`` with the images you load or build.

:envvar:`GLOW_DEPLOYMENT`
-------------------------

Set :envvar:`GLOW_DEPLOYMENT` on the solution API and UI processes to match how Compose runs them:

- **Single-container** — ``SingleContainer`` on the combined application container.
- **Multi-container** — ``DockerCompose`` on the API and UI services. ``DockerCompose`` is deprecated. GLOW still
  accepts it and reads it as ``MultiContainer`` (see :ref:`environment_variables`).

After you change topology, update ``GLOW_DEPLOYMENT`` in every ``compose.yaml`` and ``.env`` file you use, and in any
custom environment files that override those values.

HPS and product extras
----------------------

The ``standalone-with-hps`` and ``distributed-deployment-template`` Compose files set ``EXTRAS: "hps"`` on the build.
That adds the ``core-hps`` ``ansys-saf-sdk`` extra inside the image build. You can instead add ``core-hps`` to
``pyproject.toml``, run ``uv lock`` from the solution root directory, and build without relying on ``EXTRAS``.

Related pages
=============

- :ref:`deploy_on_premise`
- :ref:`ug-add-deployment`
- :ref:`ug-deployment-topology-choice`
- :ref:`ug-run-docker-compose`