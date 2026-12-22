.. _prerequisites_uv:

UV
##

UV is required for SAF solutions that use UV for dependency management. Poetry-based
solutions do not require UV unless you are migrating them to UV.

Install UV before setting up a UV-based solution. See the `official UV installation
instructions <https://docs.astral.sh/uv/getting-started/installation/>`_ for
platform-specific installation methods.

For example:

.. tab-set::

   .. tab-item:: Windows

      Install UV with WinGet:

      .. code-block:: powershell

         winget install --id=astral-sh.uv -e

   .. tab-item:: Linux

      Install UV with the installation script:

      .. code-block:: bash

         curl -LsSf https://astral.sh/uv/install.sh | sh

Open a new terminal if needed, then verify that UV is available on ``PATH``:

.. code-block:: console

   uv --version
