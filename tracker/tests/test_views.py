import pytest
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from tracker.models import Transaction
from pytest_django.asserts import assertTemplateUsed


@pytest.mark.django_db
def test_total_values_appear_on_list_page(user_transactions, client):
    user = user_transactions[0].user
    client.force_login(user)

    income_total = sum(t.amount for t in user_transactions if t.type == 'income')
    expense_total = sum(t.amount for t in user_transactions if t.type == 'expense')
    net = income_total - expense_total

    response = client.get(reverse('transactions-list'))
    assert response.context['total_expenses'] == expense_total
    assert response.context['total_income'] == income_total
    assert response.context['net_income'] == net


@pytest.mark.django_db
def test_transaction_type_filter(user_transactions, client):
    user = user_transactions[0].user
    client.force_login(user)

    # income check
    response = client.get(reverse('transactions-list'), {'transaction_type': 'income'})
    qs = response.context['filter'].qs
    assert qs.count() > 0
    assert all(t.type == 'income' for t in qs)

    # expense check
    response = client.get(reverse('transactions-list'), {'transaction_type': 'expense'})
    qs = response.context['filter'].qs
    assert qs.count() > 0
    assert all(t.type == 'expense' for t in qs)


@pytest.mark.django_db
def test_start_and_end_date(user_transactions, client):
    user = user_transactions[0].user
    client.force_login(user)

    # Ensure at least one transaction exists within the 120-day window
    recent_tx = user_transactions[0]
    recent_tx.date = timezone.now() - timedelta(days=10)
    recent_tx.save()

    start_date_cutoff = timezone.localdate() - timedelta(days=120)
    response = client.get(reverse('transactions-list'), {'start_date': start_date_cutoff})

    qs = response.context['filter'].qs
    assert qs.count() > 0
    for transaction in qs:
        assert timezone.localtime(transaction.date).date() >= start_date_cutoff

    end_date_cutoff = timezone.localdate() - timedelta(days=20)
    response = client.get(reverse('transactions-list'), {'end_date': end_date_cutoff})

    qs = response.context['filter'].qs
    assert qs.count() > 0
    for transaction in qs:
        assert timezone.localtime(transaction.date).date() <= end_date_cutoff


@pytest.mark.django_db
def test_category_filter(user_transactions, client):
    user = user_transactions[0].user
    client.force_login(user)

    category_pks = list(
        {t.category.pk for t in user_transactions}
    )[:2]

    response = client.get(reverse('transactions-list'), {'category': category_pks})
    qs = response.context['filter'].qs

    assert qs.count() > 0
    assert all(t.category_id in category_pks for t in qs)


@pytest.mark.django_db
def test_add_transaction_request(user, transaction_dict_params, client):
    client.force_login(user)
    user_transaction_count = Transaction.objects.filter(user=user).count()

    # send request with transaction data
    response = client.post(
        reverse('create-transaction'),
        transaction_dict_params,
        follow=True
    )

    # assert the count has increased
    assert Transaction.objects.filter(user=user).count() == user_transaction_count + 1
    assertTemplateUsed(response, 'tracker/partials/transaction-success.html')


@pytest.mark.django_db
def test_cannot_add_transaction_with_negative_amount(user, transaction_dict_params, client):
    client.force_login(user)
    user_transaction_count = Transaction.objects.filter(user=user).count()

    transaction_dict_params['amount'] = -44
    response = client.post(
        reverse('create-transaction'),
        transaction_dict_params,
        follow=True
    )

    assert Transaction.objects.filter(user=user).count() == user_transaction_count
    assertTemplateUsed(response, 'tracker/partials/create_transaction.html')
    assert response.context['form'].errors


@pytest.mark.django_db
def test_update_transaction_request(user, transaction_dict_params, client):
    client.force_login(user)
    assert Transaction.objects.filter(user=user).count() == 1

    transaction = Transaction.objects.first()

    # update the transaction via a POST request - mutate the dict params
    new_date = timezone.now()
    transaction_dict_params['amount'] = 40
    transaction_dict_params['date'] = new_date

    client.post(
        reverse('update-transaction', kwargs={'pk': transaction.pk}),
        transaction_dict_params
    )

    # check the request has UPDATED, not created a new transaction
    assert Transaction.objects.filter(user=user).count() == 1
    transaction = Transaction.objects.first()
    assert transaction.amount == 40
    assert transaction.date == new_date

@pytest.mark.django_db
def test_deleate_transaction_request(user, transaction_dict_params, client):
    client.force_login(user)
    assert Transaction.objects.filter(user=user).count() == 1
    transaction = Transaction.objects.first()

    # send DELETE request
    client.delete(
        reverse('delete-transaction', kwargs={'pk' : transaction.pk} )
    )

    assert Transaction.objects.filter(user=user).count() == 0









