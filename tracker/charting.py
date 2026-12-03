import plotly.express as px

# FOR DATE SORTING
from datetime import timedelta
from django.utils import timezone
from django.db.models import Sum
from django.db.models.functions import TruncDate


def plot_income_expenses_bar_chart(qs, days=7):
    start_date = timezone.localdate() - timedelta(days=days - 1)

    daily_totals = (
        qs.filter(type='expense', date__date__gte=start_date)
        .annotate(day=TruncDate('date'))
        .values('day')
        .annotate(total=Sum('amount'))
    )

    totals_by_day = {row['day']: float(row['total']) for row in daily_totals}

    dates = []
    amounts = []

    for i in range(days):
        current_day = start_date + timedelta(days=i)
        dates.append(current_day)
        amounts.append(totals_by_day.get(current_day,0))

    fig = px.bar(x=dates, y=amounts, labels={'x': 'date', 'y':'Expenditure ($)'})
    return fig.to_html(full_html=False, include_plotlyjs='cdn')

    return fig

def plot_income_expenses_line_chart(qs):
    pass



def plot_income_expenses_pie_chart(qs):
    pass

