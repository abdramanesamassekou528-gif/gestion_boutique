"""Journal de stock immuable au niveau de la base : aucun UPDATE ni DELETE n'est accepté."""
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
"""

DROP = """
DROP TRIGGER IF EXISTS stockmovement_immuable ON operations_stockmovement;
DROP FUNCTION IF EXISTS operations_stockmovement_immuable();
"""


class Migration(migrations.Migration):
    dependencies = [("operations", "0001_initial")]
    operations = [migrations.RunSQL(CREATE, reverse_sql=DROP)]
