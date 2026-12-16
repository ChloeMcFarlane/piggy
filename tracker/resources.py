from import_export import resources, fields
from import_export.widgets import ForeignKeyWidget
from tracker.models import Transaction, Category


class CategoryNameWidget(ForeignKeyWidget):
    """Match a category by name, ignoring capitals and stray spaces, with a readable error."""

    def clean(self, value, row=None, **kwargs):
        if value is None or not str(value).strip():
            return None
        name = str(value).strip()
        try:
            return self.model.objects.get(name__iexact=name)
        except self.model.DoesNotExist:
            raise ValueError(f"Category '{name}' does not exist")


class TransactionResource(resources.ModelResource):
    category = fields.Field(
        column_name='category',
        attribute='category',
        widget=CategoryNameWidget(Category, field='name'),
    )

    def before_import_row(self, row, **kwargs):
        # "$1,200.50" -> "1200.50"
        if row.get('amount') is not None:
            row['amount'] = str(row['amount']).replace('$', '').replace(',', '').strip()
        # "Expense" / " INCOME " -> "expense" / "income"
        if row.get('type') is not None:
            row['type'] = str(row['type']).strip().lower()

    def after_init_instance(self, instance, new, row, **kwargs):
        user = kwargs.get('user')
        if user is not None:
            instance.user = user

    class Meta:
        model = Transaction
        import_id_fields = ()
        # reject rows the model would not accept (e.g. a type that isn't income/expense)
        clean_model_instances = True
        fields = (
            'amount',
            'title',
            'type',
            'date',
            'category',
        )