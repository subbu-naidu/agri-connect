from datetime import date, datetime, timedelta
from decimal import Decimal

from models import PlatformCost, PlatformSetting, PurchaseRequest, Transaction, db
from services.finance_common import ZERO, decimal_value, money_value


def get_platform_setting():
    setting = PlatformSetting.query.order_by(PlatformSetting.id).first()
    if setting is None:
        setting = PlatformSetting(commission_rate=Decimal("2.00"))
        db.session.add(setting)
        db.session.flush()
    return setting


def month_start(value):
    return value.replace(day=1)


def shift_month(value, delta):
    month_index = value.year * 12 + value.month - 1 + delta
    year, month = divmod(month_index, 12)
    return date(year, month + 1, 1)


def month_keys(start, end):
    if start is None or end is None or start > end:
        return []
    current = month_start(start)
    last = month_start(end)
    keys = []
    while current <= last:
        keys.append(current)
        current = shift_month(current, 1)
    return keys


def _in_range(value, start, end):
    if value is None:
        return False
    day = value.date() if isinstance(value, datetime) else value
    return (start is None or day >= start) and (end is None or day <= end)


def _transaction_commission(transaction):
    if transaction.commission_rate is None:
        return None
    return money_value(
        decimal_value(transaction.amount) * decimal_value(transaction.commission_rate) / 100
    )


def build_admin_finance_report(start=None, end=None, what_if_rate=None, what_if_costs=None):
    transactions = Transaction.query.join(
        PurchaseRequest, Transaction.request_id == PurchaseRequest.id
    ).filter(PurchaseRequest.request_status == "accepted").all()
    costs = PlatformCost.query.order_by(PlatformCost.date, PlatformCost.id).all()
    selected_transactions = [
        row for row in transactions if _in_range(row.created_at, start, end)
    ]
    selected_costs = [row for row in costs if _in_range(row.date, start, end)]

    activity_dates = [
        (row.created_at.date() if isinstance(row.created_at, datetime) else row.created_at)
        for row in selected_transactions if row.created_at
    ] + [row.date for row in selected_costs if row.date]
    range_start = start or (min(activity_dates) if activity_dates else None)
    range_end = end or date.today()
    keys = month_keys(range_start, range_end)
    by_month = {
        key: {"gmv": ZERO, "commission": ZERO, "unpriced": ZERO, "costs": ZERO, "count": 0}
        for key in keys
    }

    for transaction in selected_transactions:
        if not transaction.created_at:
            continue
        key = month_start(transaction.created_at.date())
        month = by_month.setdefault(
            key, {"gmv": ZERO, "commission": ZERO, "unpriced": ZERO, "costs": ZERO, "count": 0}
        )
        amount = decimal_value(transaction.amount)
        month["gmv"] += amount
        month["count"] += 1
        commission = _transaction_commission(transaction)
        if commission is None:
            month["unpriced"] += amount
        else:
            month["commission"] += commission

    for cost in selected_costs:
        if not cost.date:
            continue
        key = month_start(cost.date)
        month = by_month.setdefault(
            key, {"gmv": ZERO, "commission": ZERO, "unpriced": ZERO, "costs": ZERO, "count": 0}
        )
        month["costs"] += decimal_value(cost.amount)

    monthly_rows = []
    for key in sorted(by_month):
        data = by_month[key]
        net = data["commission"] - data["costs"]
        monthly_rows.append({
            "date": key,
            "label": key.strftime("%b %Y"),
            "gmv": money_value(data["gmv"]),
            "commission": money_value(data["commission"]),
            "unpriced": money_value(data["unpriced"]),
            "costs": money_value(data["costs"]),
            "net": money_value(net),
            "count": data["count"],
            "has_data": bool(data["count"] or data["costs"] or data["unpriced"]),
        })

    summary_periods = _summary_periods(transactions, costs)
    categories = {}
    farmers = {}
    products = {}
    for transaction in selected_transactions:
        commission = _transaction_commission(transaction)
        product = transaction.request.product if transaction.request else None
        if product is None:
            continue
        farmer_name = product.farmer.name if product.farmer else "Unavailable"
        farmers[farmer_name] = farmers.get(farmer_name, ZERO) + decimal_value(transaction.amount)
        products[product.product_name] = products.get(product.product_name, ZERO) + decimal_value(
            transaction.amount
        )
        if commission is not None:
            category = product.category
            categories[category] = categories.get(category, ZERO) + commission

    insights = _deterministic_insights(monthly_rows, selected_transactions, selected_costs)
    rate = decimal_value(what_if_rate, decimal_value(get_platform_setting().commission_rate))
    monthly_gmv = sum((row["gmv"] for row in monthly_rows), ZERO)
    month_count = max(1, len(monthly_rows))
    projected_commission = monthly_gmv / month_count * rate / 100
    assumed_costs = decimal_value(
        what_if_costs,
        (sum((decimal_value(row.amount) for row in selected_costs), ZERO) / month_count),
    )
    return {
        "monthly_rows": monthly_rows,
        "summary_periods": summary_periods,
        "selected_gmv": money_value(sum((row["gmv"] for row in monthly_rows), ZERO)),
        "selected_commission": money_value(sum((row["commission"] for row in monthly_rows), ZERO)),
        "selected_costs": money_value(sum((decimal_value(row.amount) for row in selected_costs), ZERO)),
        "selected_net": money_value(
            sum((row["commission"] for row in monthly_rows), ZERO)
            - sum((decimal_value(row.amount) for row in selected_costs), ZERO)
        ),
        "unpriced_transactions": sum(1 for row in selected_transactions if row.commission_rate is None),
        "selected_start": start,
        "selected_end": end,
        "period_key": f"{start or 'all'}:{end or 'today'}",
        "chart": {
            "labels": [row["label"] for row in monthly_rows],
            "gmv": [float(row["gmv"]) for row in monthly_rows],
            "commission": [float(row["commission"]) for row in monthly_rows],
            "costs": [float(row["costs"]) for row in monthly_rows],
            "net": [float(row["net"]) for row in monthly_rows],
            "net_colors": ["#1b5e20" if row["net"] >= 0 else "#b42318" for row in monthly_rows],
            "category_labels": list(categories),
            "category_values": [float(value) for value in categories.values()],
            "farmer_labels": sorted(farmers, key=farmers.get, reverse=True)[:8],
            "farmer_values": [
                float(farmers[name]) for name in sorted(farmers, key=farmers.get, reverse=True)[:8]
            ],
            "product_labels": sorted(products, key=products.get, reverse=True)[:8],
            "product_values": [
                float(products[name]) for name in sorted(products, key=products.get, reverse=True)[:8]
            ],
        },
        "insights": insights,
        "what_if": {
            "rate": rate,
            "costs": money_value(assumed_costs),
            "commission": money_value(projected_commission),
            "net": money_value(projected_commission - assumed_costs),
            "months": month_count,
        },
        "active_months": [row for row in monthly_rows if row["has_data"]],
        "aggregates_for_llm": {
            "selected_gmv": str(money_value(sum((row["gmv"] for row in monthly_rows), ZERO))),
            "selected_commission_due": str(money_value(sum((row["commission"] for row in monthly_rows), ZERO))),
            "selected_platform_costs": str(money_value(sum((decimal_value(row.amount) for row in selected_costs), ZERO))),
            "selected_net_result": str(money_value(
                sum((row["commission"] for row in monthly_rows), ZERO)
                - sum((decimal_value(row.amount) for row in selected_costs), ZERO)
            )),
            "months_with_activity": len([row for row in monthly_rows if row["has_data"]]),
            "top_commission_categories": sorted(
                [{"category": key, "commission_due": str(money_value(value))}
                 for key, value in categories.items()],
                key=lambda row: Decimal(row["commission_due"]), reverse=True,
            )[:5],
        },
    }


def _summary_periods(transactions, costs):
    today = date.today()
    current_month = month_start(today)
    last_month = shift_month(current_month, -1)
    six_months = shift_month(current_month, -5)
    definitions = {
        "this_month": (current_month, today),
        "last_month": (last_month, current_month - timedelta(days=1)),
        "last_six_months": (six_months, today),
        "all_time": (None, today),
    }
    result = {}
    for key, (start, end) in definitions.items():
        rows = [row for row in transactions if _in_range(row.created_at, start, end)]
        costs_in_period = [row for row in costs if _in_range(row.date, start, end)]
        gmv = sum((decimal_value(row.amount) for row in rows), ZERO)
        commission = sum(
            (value for value in (_transaction_commission(row) for row in rows) if value is not None),
            ZERO,
        )
        total_costs = sum((decimal_value(row.amount) for row in costs_in_period), ZERO)
        result[key] = {
            "gmv": money_value(gmv),
            "commission": money_value(commission),
            "costs": money_value(total_costs),
            "net": money_value(commission - total_costs),
            "unpriced": sum(1 for row in rows if row.commission_rate is None),
        }
    return result


def _deterministic_insights(monthly_rows, transactions, costs):
    active = [row for row in monthly_rows if row["has_data"]]
    result = {
        "month_over_month": None,
        "moving_average": None,
        "trend": "Not enough data yet",
        "best_month": None,
        "worst_month": None,
        "top_categories": [],
        "cost_to_commission": None,
        "break_even": None,
        "forecast": None,
        "forecast_note": "Not enough data yet",
    }
    if active:
        result["best_month"] = max(active, key=lambda row: row["net"])
        result["worst_month"] = min(active, key=lambda row: row["net"])
    if len(monthly_rows) >= 2:
        previous, current = monthly_rows[-2:]
        if shift_month(previous["date"], 1) == current["date"] and previous["net"] != 0:
            result["month_over_month"] = money_value(
                (current["net"] - previous["net"]) / abs(previous["net"]) * 100
            )
    if len(active) >= 3:
        moving = sum((row["net"] for row in active[-3:]), ZERO) / 3
        result["moving_average"] = money_value(moving)
        x_values = [row["date"].year * 12 + row["date"].month for row in active]
        y_values = [float(row["net"]) for row in active]
        x_mean = sum(x_values) / len(x_values)
        y_mean = sum(y_values) / len(y_values)
        denominator = sum((value - x_mean) ** 2 for value in x_values)
        slope = (
            sum((x - x_mean) * (y - y_mean) for x, y in zip(x_values, y_values)) / denominator
            if denominator else 0
        )
        result["trend"] = "Upward" if slope > 0 else "Downward" if slope < 0 else "Stable"
        latest_x = x_values[-1]
        result["forecast"] = [
            money_value(Decimal(str(y_mean + slope * (latest_x + offset - x_mean))))
            for offset in range(1, 4)
        ]
        result["forecast_note"] = "Estimate based on past data, not a guarantee."

    commission = sum((row["commission"] for row in monthly_rows), ZERO)
    total_costs = sum((decimal_value(row.amount) for row in costs), ZERO)
    result["cost_to_commission"] = (
        money_value(total_costs / commission * 100)
        if commission > 0 else None
    )
    known_months = [row for row in active if row["commission"] or row["costs"]]
    if known_months:
        average_monthly_costs = sum((row["costs"] for row in known_months), ZERO) / len(known_months)
        rated = [row for row in transactions if _transaction_commission(row) is not None]
        average_commission = (
            sum((_transaction_commission(row) for row in rated), ZERO) / len(rated)
            if rated else ZERO
        )
        result["break_even"] = {
            "average_monthly_costs": money_value(average_monthly_costs),
            "transactions_needed": (
                money_value(average_monthly_costs / average_commission)
                if average_commission > 0 else None
            ),
        }
    return result
