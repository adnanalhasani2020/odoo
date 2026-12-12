# Family addon transition

For new deployments, use the 20.0 core and the independent [odoo-family repository](https://github.com/adnanalhasani2020/odoo-family), together with its pinned phone identity dependency. Configure a single source for matjari_family on addons_path.

For databases already running the former prototype from this branch, keep the existing revision until a data migration has been validated on a restored copy. The independent addon reuses the technical name with a different model layout. A source swap alone does not migrate existing grants, approvals or accounting history.
