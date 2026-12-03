from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_http_methods
from django.conf import settings
from django_htmx.http import retarget

from tracker.charting import plot_income_expenses_pie_chart, plot_income_expenses_line_chart, plot_income_expenses_bar_chart

from tracker.models import Transaction, Category
from tracker.filter import TransactionFilter
from tracker.forms import TransactionForm


def home(request):
    return render(request, 'index.html')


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
            'recent_transactions': transactions[:10],
            'filter': transaction_filter,
            'total_income': total_income,
            'total_expenses': total_expenses,
            'net_income': total_income - total_expenses,
            'bar_chart': bar_chart,
            'selected_days': days,
            'line_chart': line_chart,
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
    transaction.delete()
    context = {
        'message': f'Transaction of {transaction.amount} on {transaction.date} was deleted successfully!'
    }
    return render(request, 'tracker/partials/transaction-success.html', context)


