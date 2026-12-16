.. _deploy:

Deploy
######

SAF solution applications can be deployed in several environments, from single-user desktop installations
to multi-user on-premise platforms.

.. grid:: 3
   :gutter: 4
   :class-container: onboarding-cards

   .. grid-item-card:: :material-outlined:`computer;1.75em` Desktop deployment
      :class-card: highlight-card
      :link-type: doc
      :link: desktop
      :shadow: lg

      Install and run a solution application on a single Windows or Linux machine for individual use.

   .. grid-item-card:: :material-outlined:`dns;1.75em` On-premise deployment
      :class-card: highlight-card
      :link-type: doc
      :link: on_premise
      :shadow: lg

      Deploy a multi-user platform using Windows services, Docker Compose, or K3s for organizational use.

   .. grid-item-card:: :material-outlined:`swap_horiz;1.75em` :ref:`ug-deployment-migration`
      :class-card: highlight-card
      :link-type: doc
      :link: deployment_migration
      :shadow: lg

      Update solution ``deployments/`` files from the CLI or move from an earlier container layout.

.. toctree::
   :maxdepth: 2
   :hidden:

   desktop
   on_premise
   deployment_migration
