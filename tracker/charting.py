import plotly.express as px

# FOR DATE SORTING
from datetime import timedelta
from django.utils import timezone
from django.db.models import Sum
from django.db.models.functions import TruncDate

import plotly.graph_objects as go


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

def plot_income_expenses_line_chart(qs, days=7):
    start_date = timezone.localdate() - timedelta(days=days - 1)

    daily_totals = (
            qs.filter(date__date__gte=start_date)
            .annotate(day=TruncDate('date'))
            .values('day', 'type')
            .annotate(total=Sum('amount'))
        )
    
    lookup = {(row['day'], row['type']): float(row['total']) for row in daily_totals}

    dates, income_amounts, expense_amounts = [], [], []

    for i in range(days):
        current_day = start_date + timedelta(days=i)
        dates.append(current_day)
        income_amounts.append(lookup.get((current_day, 'income'), 0))
        expense_amounts.append(lookup.get((current_day, 'expense'), 0))
    
    fig = go.Figure()

    fig.add_trace(go.Bar(
        x=dates,
        y=income_amounts,
        name='Income',
        # MONEY GREEN $$$
        marker_color='#2E9E82',
        marker_cornerradius=5,
    ))

    fig.add_trace(go.Scatter(
            x=dates,
            y=expense_amounts,
            name='Expenses',
            mode='lines+markers',
            # IN THE RED, RED :(
            line=dict(color='#950F37', width=3),
            marker=dict(size=7, color='#950F37'),
        ))

    fig.update_layout(
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(0,0,0,0)',
        margin=dict(l=20, r=20, t=20, b=20),
        font=dict(
            family="Prompt, sans-serif",
            size=13,
            color='#302f2e',
            ),
            legend=dict(
                orientation='h', 
                yanchor='bottom',
                y=1.02, 
                xanchor='right', 
                x=1
                )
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
        color_discrete_sequence=['#270214ff', '#6d2245ff', '#c24781ff', '#e2659fff', '#f977b3ff', '#c0b3c2ff', '#a0cfc7ff', '#5cc1aaff', '#2e9e82ff', '#107e5dff' ],
        hole=0.55,
    )

    fig.update_layout(
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(0,0,0,0)',
        height=300,
        margin=dict(l=0, r=0, t=0, b=0),
        font=dict(
            family="Prompt, sans-serif",
            size=10,
            color='#302f2e',
            ),

        legend=dict(
            orientation='h',
            yanchor='top',
            y=-0.05,
            entrywidth=0.45,
            entrywidthmode='fraction',
        ),
    )

    fig.update_traces(
        textposition='inside',
        textinfo='percent',
    )

    # COLOR WAY

        # --midnight-violet: #270214ff;
        # --crimson-violet: #6d2245ff;
        # --fuchsia-plum: #c24781ff;
        # --sweet-peony: #e2659fff;
        # --pink-carnation: #f977b3ff;
        # --thistle: #c0b3c2ff;
        # --pearl-aqua: #a0cfc7ff;
        # --ocean-mist: #5cc1aaff;
        # --seagrass: #2e9e82ff;
        # --jungle-teal: #107e5dff;

    return fig.to_html(full_html=False, include_plotlyjs='cdn', config={'displayModeBar': False})



    

