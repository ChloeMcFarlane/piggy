from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_http_methods
from django.conf import settings
from django_htmx.http import retarget

from tracker.charting import plot_income_expenses_pie_chart, plot_income_expenses_line_chart, plot_income_expenses_bar_chart

from tracker.models import Transaction, Category
from tracker.filter import TransactionFilter
from tracker.forms import TransactionForm
from tracker.resources import TransactionResource

from tablib import Dataset

# FOR BANK PARSER
import csv
import io
from tracker.bank_parser import decode_csv_bytes, parse_bank_csv


def get_greeting():
    """
    Greeting based on the visitor's local hour.
    TimezoneMiddleware activates the timezone from the django_timezone cookie,
    so timezone.localtime() already returns the visitor's local time.
    """
    hour = timezone.localtime().hour
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 18:
        return "Good afternoon"
    return "Good evening"


def home(request):
    # /home/ used to render a template that doesn't exist; send people to the real home page
    return redirect('index')


def index(request):
    context = {}
    if request.user.is_authenticated:
        transactions = Transaction.objects.filter(user=request.user).select_related('category')
        
        total_income = transactions.get_total_income()
        total_expenses = transactions.get_total_expenses()

        transaction_filter = TransactionFilter(
            request.GET,
            queryset = Transaction.objects.filter(user=request.user).select_related('category')
        )

        # FILTER FOR BAR CHART TIMELINE SELECTION:
        try:
            days = int(request.GET.get('days', 7))
        except ValueError:
            days = 7

        if days not in [7, 30, 90]:
            days = 7

        # FILTER FOR LINE CHART TIMELINE SELECTION:
        try:
            line_days = int(request.GET.get('line_days', 7))
        except ValueError:
            line_days = 7

        if line_days not in [7, 30, 90]:
            line_days = 7

        
        # bar chart
        bar_chart = plot_income_expenses_bar_chart(transactions, days=days)
        
        # line chart
        selected_category = request.GET.get('category', 'all')
        line_chart = plot_income_expenses_line_chart(transactions, days=line_days)
        
        # pie chart
        pie_chart = plot_income_expenses_pie_chart(transactions)

        context = {
            'greeting': get_greeting(),
            'recent_transactions': transactions[:10],
            'filter': transaction_filter,
            'total_income': total_income,
            'total_expenses': total_expenses,
            'net_income': total_income - total_expenses,
            'bar_chart': bar_chart,
            'selected_days': days,
            'line_chart': line_chart,
            'line_days': line_days,
            'selected_category': selected_category,
            'categories': Category.objects.all(),
            'pie_chart' : pie_chart,
        }

    return render(request, 'tracker/index.html', context)


@login_required
def transactions_list(request):
    transaction_filter = TransactionFilter(
        request.GET,
        request=request,
        queryset=Transaction.objects.filter(user=request.user).select_related('category')
    )
    total_income = transaction_filter.qs.get_total_income()
    total_expenses = transaction_filter.qs.get_total_expenses()

    context = {
        'filter': transaction_filter,
        'total_income': total_income,
        'total_expenses': total_expenses,
        'net_income': total_income - total_expenses,
    }

    if request.htmx and not request.htmx.history_restore_request:
        response = render(request, 'tracker/partials/transactions-container.html', context)
    else:
        response = render(request, 'tracker/transactions-list.html', context)

    response['Vary'] = 'HX-Request'
    return response


@login_required
def create_transaction(request):
    if request.method == 'POST':
        form = TransactionForm(request.POST)
        if form.is_valid():
            transaction = form.save(commit=False)
            transaction.user = request.user
            transaction.save()
            request.session['success_message'] = "Transaction was added successfully!"
            if request.htmx:
                response = HttpResponse()
                response['HX-Redirect'] = reverse('transaction-success')
                return response
            return redirect('transaction-success')
    else:
        form = TransactionForm()

    return render(request, 'tracker/partials/create_transaction.html', {'form': form})


@login_required
def transaction_success(request):
    message = request.session.pop('success_message', None)
    if message is None:
        return redirect('transactions-list')
    return render(request, 'tracker/partials/transaction-success.html', {'message': message})

@login_required
def update_transaction(request, pk):
    transaction = get_object_or_404(Transaction, pk=pk, user=request.user) 
    if request.method == 'POST':
        form = TransactionForm(request.POST, instance = transaction)
        if form.is_valid():
            transaction = form.save()
            request.session['success_message'] = "Transaction was updated successfully!"
            if request.htmx:
                response = HttpResponse()
                response['HX-Redirect'] = reverse('transaction-success')
                return response
            return redirect('transaction-success')
        else:
            context = {
            'form': form,
            'transaction' : transaction,
            }
            response = render(request, 'tracker/partials/update-transaction.html', context)
            return retarget(response, '#transaction-block')


    context = {
        'form': TransactionForm(instance=transaction),
        'transaction' : transaction,
    }
    return render(request, 'tracker/partials/update-transaction.html', context)

@login_required
@require_http_methods(["DELETE"])
def delete_transaction(request, pk):
    transaction = get_object_or_404(Transaction, pk=pk, user=request.user)
    amount = transaction.amount
    when = timezone.localtime(transaction.date).strftime('%b %d, %Y')
    transaction.delete()

    request.session['success_message'] = f'Transaction of ${amount} on {when} was deleted successfully!'

    # HTMX request: ask the browser to load the success page as a normal full page
    response = HttpResponse()
    response['HX-Redirect'] = reverse('transaction-success')
    return response

@login_required
def export(request):
    if request.htmx:
        return HttpResponse(headers={'HX-Redirect' : request.get_full_path()})

    transaction_filter = TransactionFilter(
        request.GET,
        request=request,
        queryset=Transaction.objects.filter(user=request.user).select_related('category')
    )

    data = TransactionResource().export(transaction_filter.qs)
    response = HttpResponse(data.csv, content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="transactions.csv"'

    return response


REQUIRED_IMPORT_COLUMNS = {'amount', 'type', 'date', 'category'}


def _is_standard_export(text):
    """Return True if the first non-empty row already matches TransactionResource headers."""
    for row in csv.reader(io.StringIO(text)):
        headers = {cell.strip().lower() for cell in row if cell.strip()}
        if headers:
            return REQUIRED_IMPORT_COLUMNS.issubset(headers)
    return False


@login_required
def import_data(request):
    template = 'tracker/partials/import_data_form.html' if request.htmx else 'tracker/partials/import_data.html'

    if request.method == 'POST':
        file = request.FILES.get('file')
        if not file:
            return render(request, template, {'error': 'Please choose a CSV file.'})

        text = decode_csv_bytes(file.read())
        dataset = Dataset()
        extra_note = ''

        if _is_standard_export(text):
            dataset.load(text, format='csv')
            dataset.headers = [str(h).strip().lower() for h in (dataset.headers or [])]
            if len(dataset) == 0:
                return render(request, template, {'error': 'The file has a header row but no transactions.'})
        else:
            positive_is_expense = request.POST.get('positive_is_expense') == 'on'
            skip_transfers = request.POST.get('skip_transfers', 'on') == 'on'

            parsed = parse_bank_csv(
                text,
                positive_is_expense=positive_is_expense,
                skip_transfers=skip_transfers,
            )
            if parsed.error:
                return render(request, template, {'error': parsed.error})
            if not parsed.rows:
                return render(request, template, {'error': 'No valid transactions were found in that file.'})

            # Ensure every guessed category exists so CategoryNameWidget finds it
            for cat_name in {r.category for r in parsed.rows}:
                Category.objects.get_or_create(name=cat_name)

            dataset.headers = ['amount', 'type', 'date', 'category']
            for r in parsed.rows:
                dataset.append([
                    str(r.amount),
                    r.type,
                    r.date.strftime('%Y-%m-%d 00:00:00'),
                    r.category,
                ])

            notes = []
            if parsed.transfers:
                notes.append(f"Skipped {parsed.transfers} transfers/card payments.")
            notes.extend(parsed.warnings)
            if notes:
                extra_note = " (" + " ".join(notes) + ")"

        resource = TransactionResource()
        result = resource.import_data(dataset, dry_run=True, user=request.user)

        if not result.has_errors() and not result.invalid_rows:
            resource.import_data(dataset, dry_run=False, user=request.user)
            request.session['success_message'] = f"{len(dataset)} transactions were imported successfully!{extra_note}"
            if request.htmx:
                response = HttpResponse()
                response['HX-Redirect'] = reverse('transaction-success')
                return response
            return redirect('transaction-success')

        errors = [
            f"Row {i}: {err.error}"
            for i, row in enumerate(result, start=1)
            for err in row.errors
        ] + [
            f"Row {row.number}: {row.error}"
            for row in result.invalid_rows
        ]
        return render(request, template, {'errors': errors})

    return render(request, template)