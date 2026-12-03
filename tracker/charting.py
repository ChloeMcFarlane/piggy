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

    fig.update_layout(
    paper_bgcolor='rgba(0,0,0,0)',
    plot_bgcolor='rgba(0,0,0,0)',
    margin=dict(l=20, r=20, t=20, b=20),
    font=dict(
        family="Prompt, sans-serif",
        size=13,
        color='#f9f5eb',
        ),
    bargap=0,
    )

    fig.update_traces(
        marker_color='#f8a6c7',
        marker_cornerradius=5,
    )

    return fig.to_html(
        full_html=False, 
        include_plotlyjs='cdn',
        config={'displayModeBar': False }
        )

def plot_income_expenses_line_chart(qs, category=None):
    if category and category != 'all':
        qs = qs.filter(category__name=category)

    daily_totals = (
        qs.annotate(day=TruncDate('date'))
        .values('day', 'type')
        .annotate(total=Sum('amount'))
        .order_by('day')
    )

    all_days = sorted({row['day'] for row in daily_totals})
    lookup = {(row['day'], row['type']): float(row['total']) for row in daily_totals}

    dates, amounts, types = [], [], []
    for day in all_days:
        dates.extend([day, day])
        amounts.extend([
            lookup.get((day,'income'), 0),
            lookup.get((day,'expense'), 0),
        ])

        types.extend(['Income', 'Expense'])

    fig = px.line(
        x=dates,
        y=amounts,
        color=types,
        markers=True,
        labels={'x': 'Date', 'y': 'Amount($)', 'color' :''},
        color_discrete_map={'Income' : '#04a777', 'Expense': '#8f0144'},
    )

    fig.update_layout(
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(0,0,0,0)',
        margin=dict(l=20, r=20, t=20, b=20),
        font=dict(
            family="Prompt, sans-serif",
            size=13,
            color='#302f2e',
            ),
    )

    return fig.to_html(
        full_html=False, 
        include_plotlyjs='cdn',
        config={'displayModeBar': False },
        )



def plot_income_expenses_pie_chart(qs):

    category_totals = (
        qs.filter(type='expense')
        .values('category__name')
        .annotate(total=Sum('amount'))
        .order_by('-total')
    )

    if not category_totals:
        return

    else:
        categories = [row['category__name'] for row in category_totals]
        amounts = [float(row['total']) for row in category_totals]

    fig = px.pie(
        names=categories,
        values=amounts,
        color_discrete_sequence=['#f757a2', '#04a777', '#f8a6c7', '#7fb5e6', '#f2c14e', '#8f0144'],
    )

    fig.update_layout(
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(0,0,0,0)',
        font=dict(
            family="Prompt, sans-serif",
            size=13,
            color='#302f2e',
            ),
        margin=dict(l=10, r=10, t=10, b=10),
    )

    return fig.to_html(full_html=False, include_plotlyjs='cdn', config={'displayModeBar': False})



    

