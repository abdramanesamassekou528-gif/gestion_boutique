"""Journaux de stock et d'audit immuables au niveau de la base : aucun UPDATE ni DELETE accepté."""
from django.db import migrations

CREATE = """
CREATE FUNCTION operations_stockmovement_immuable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Le journal de stock est immuable (opération % refusée)', TG_OP
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER stockmovement_immuable
    BEFORE UPDATE OR DELETE ON operations_stockmovement
    FOR EACH ROW EXECUTE FUNCTION operations_stockmovement_immuable();

CREATE FUNCTION operations_auditlog_immuable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Le journal d''audit est immuable (opération % refusée)', TG_OP
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER auditlog_immuable
    BEFORE UPDATE OR DELETE ON operations_auditlog
    FOR EACH ROW EXECUTE FUNCTION operations_auditlog_immuable();
"""

DROP = """
DROP TRIGGER IF EXISTS stockmovement_immuable ON operations_stockmovement;
DROP FUNCTION IF EXISTS operations_stockmovement_immuable();
DROP TRIGGER IF EXISTS auditlog_immuable ON operations_auditlog;
DROP FUNCTION IF EXISTS operations_auditlog_immuable();
"""


class Migration(migrations.Migration):
    dependencies = [("operations", "0001_initial")]
    operations = [migrations.RunSQL(CREATE, reverse_sql=DROP)]
