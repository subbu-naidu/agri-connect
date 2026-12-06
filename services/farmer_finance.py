from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func

from models import Product, ProductCosts, PurchaseRequest, ProductStockAddition, Transaction, User, db
from services.finance_common import ZERO, decimal_value, money_value


COST_CATEGORIES = {
    "seeds", "fertiliser", "pesticide", "labour", "irrigation",
    "transport", "packaging", "rent", "other",
}


def parse_cost_entries(form, batch_quantity):
    method = form.get("cost_method", "simple").strip().lower()
    notes = form.get("cost_notes", "").strip()
    if method not in {"simple", "itemized"}:
        return None, "Choose simple cost per unit or itemized costs."
    if len(notes) > 1000:
        return None, "Cost notes must be 1,000 characters or fewer."
    if method == "simple":
        raw = form.get("cost_per_unit", "").strip()
        if not raw:
            return {
                "method": "simple", "cost_per_unit": None,
                "notes": notes, "entries": [],
            }, None
        value = decimal_value(raw, None)
        if value is None or value < 0 or value > Decimal("1000000000"):
            return None, "Enter a valid non-negative cost per unit."
        return {
            "method": "simple", "cost_per_unit": value,
            "notes": notes, "entries": [],
        }, None

    categories = form.getlist("cost_category")
    amounts = form.getlist("cost_amount")
    notes_list = form.getlist("cost_item_note")
    if len(categories) != len(amounts) or len(notes_list) != len(amounts):
        return None, "Each itemized cost needs a category, amount, and note field."
    entries = []
    total = ZERO
    for category, raw_amount, note in zip(categories, amounts, notes_list):
        category = category.strip().lower()
        note = note.strip()
        amount = decimal_value(raw_amount, None)
        if not raw_amount.strip() and not category and not note:
            continue
        if category not in COST_CATEGORIES or amount is None or amount <= 0 or amount > Decimal("1000000000"):
            return None, "Enter a valid category and positive amount for every itemized cost."
        if len(note) > 300:
            return None, "Each cost note must be 300 characters or fewer."
        total += amount
        entries.append({"category": category, "amount": money_value(amount), "note": note})
    quantity = decimal_value(batch_quantity)
    if not entries:
        return None, "Add at least one itemized cost."
    if quantity <= 0:
        return None, "Itemized costs require a batch quantity greater than zero."
    return {
        "method": "itemized",
        "cost_per_unit": (total / quantity).quantize(Decimal("0.0001")),
        "notes": notes,
        "entries": entries,
    }, None


def save_cost_batch(product, farmer_id, quantity, parsed, existing_batch=None):
    quantity = decimal_value(quantity)
    if existing_batch is None:
        batch = ProductStockAddition(
            product=product,
            farmer_id=farmer_id,
            quantity=quantity,
            cost_method=parsed["method"],
            cost_per_unit=parsed["cost_per_unit"],
            cost_notes=parsed["notes"],
        )
        db_batch = batch
    else:
        batch = existing_batch
        batch.cost_method = parsed["method"]
        batch.cost_per_unit = parsed["cost_per_unit"]
        batch.cost_notes = parsed["notes"]
        ProductCosts.query.filter_by(
            stock_addition_id=batch.id, farmer_id=farmer_id
        ).delete(synchronize_session=False)
        db_batch = batch
    from models import db

    db.session.add(db_batch)
    db.session.flush()
    for item in parsed["entries"]:
        db.session.add(ProductCosts(
            product_id=product.id, farmer_id=farmer_id,
            stock_addition_id=batch.id,
            category=item["category"], amount=item["amount"], note=item["note"],
        ))
    recompute_product_cost(product)
    return batch


def recompute_product_cost(product):
    additions = ProductStockAddition.query.filter_by(product_id=product.id).all()
    if not additions:
        product.cost_per_unit = None
        product.original_quantity = decimal_value(product.quantity)
        return
    product.original_quantity = sum((decimal_value(row.quantity) for row in additions), ZERO)
    costed_quantity = [
        row for row in additions if decimal_value(row.quantity) > 0
    ]
    if any(row.cost_per_unit is None for row in costed_quantity):
        product.cost_per_unit = None
    else:
        total_quantity = sum(
            (decimal_value(row.quantity) for row in costed_quantity), ZERO
        )
        total_cost = sum(
            (decimal_value(row.quantity) * decimal_value(row.cost_per_unit) for row in costed_quantity),
            ZERO,
        )
        product.cost_per_unit = (
            (total_cost / total_quantity).quantize(Decimal("0.0001"))
            if total_quantity > 0 else None
        )
    latest = max(additions, key=lambda row: (
        row.created_at.replace(tzinfo=None) if row.created_at else datetime.min
    ))
    product.cost_method = latest.cost_method
    product.cost_notes = latest.cost_notes


def period_start(period, today=None):
    today = today or date.today()
    month = today.replace(day=1)
    if period == "month":
        return month
    if period == "3months":
        return _shift_month(month, -2)
    if period == "6months":
        return _shift_month(month, -5)
    return None


def _shift_month(value, offset):
    index = value.year * 12 + value.month - 1 + offset
    year, month = divmod(index, 12)
    return date(year, month + 1, 1)


def _month(value):
    return value.replace(day=1)


def _is_in_period(value, start):
    if start is None:
        return True
    day = value.date() if isinstance(value, datetime) else value
    return day >= start


def _benchmark(product):
    price_rows = Product.query.join(User, Product.farmer_id == User.id).filter(
        func.lower(Product.product_name) == product.product_name.lower(),
        Product.id != product.id,
        Product.status == "available",
        Product.quantity > 0,
        User.is_active.is_(True),
        User.is_deleted.is_(False),
    ).with_entities(Product.price).all()
    other_prices = [decimal_value(price) for (price,) in price_rows]
    if len(other_prices) < 3:
        return {"count": len(other_prices), "enough_data": False}
    ordered = sorted(other_prices)
    midpoint = len(ordered) // 2
    median = (
        ordered[midpoint]
        if len(ordered) % 2
        else (ordered[midpoint - 1] + ordered[midpoint]) / 2
    )
    return {
        "count": len(ordered),
        "enough_data": True,
        "minimum": money_value(ordered[0]),
        "median": money_value(median),
        "maximum": money_value(ordered[-1]),
    }


def build_farmer_profit_report(farmer_id, period="all", category=""):
    start = period_start(period)
    product_query = Product.query.filter_by(farmer_id=farmer_id)
    if category:
        product_query = product_query.filter(Product.category == category)
    products = product_query.order_by(Product.product_name, Product.id).all()
    product_ids = [product.id for product in products]

    transactions = Transaction.query.join(
        PurchaseRequest, Transaction.request_id == PurchaseRequest.id
    ).filter(
        Transaction.farmer_id == farmer_id,
        PurchaseRequest.request_status == "accepted",
    ).all()
    selected_transactions = [
        row for row in transactions if _is_in_period(row.created_at, start)
        and row.request and row.request.product_id in product_ids
    ]
    all_product_transactions = [
        row for row in transactions if row.request and row.request.product_id in product_ids
    ]
    by_product = defaultdict(list)
    for transaction in selected_transactions:
        if transaction.request:
            by_product[transaction.request.product_id].append(transaction)

    rows = []
    known_cost_total = ZERO
    revenue_total = ZERO
    profit_total = ZERO
    has_unknown_cost = False
    total_units_sold = ZERO
    cost_breakdown = defaultdict(lambda: ZERO)
    for product in products:
        sales = by_product[product.id]
        revenue = sum((decimal_value(row.amount) for row in sales), ZERO)
        sold = sum((decimal_value(row.quantity) for row in sales), ZERO)
        unknown_cost = any(row.product_cost_per_unit is None for row in sales)
        cost_of_goods = (
            None if unknown_cost else sum(
                (decimal_value(row.quantity) * decimal_value(row.product_cost_per_unit) for row in sales),
                ZERO,
            )
        )
        profit = (
            None if cost_of_goods is None or (not sales and product.cost_per_unit is None)
            else revenue - cost_of_goods
        )
        avg_price = (revenue / sold) if sold > 0 else None
        current_cost = decimal_value(product.cost_per_unit, None)
        listed_price = decimal_value(product.price)
        per_unit_profit = listed_price - current_cost if current_cost is not None else None
        margin = (
            (profit / revenue * 100)
            if profit is not None and revenue > 0 else (ZERO if profit == ZERO else None)
        )
        markup = (
            (profit / cost_of_goods * 100)
            if profit is not None and cost_of_goods and cost_of_goods > 0 else None
        )
        remaining = decimal_value(product.quantity)
        unsold_cost_value = remaining * current_cost if current_cost is not None else None
        potential_profit = remaining * per_unit_profit if per_unit_profit is not None else None
        target_margin = decimal_value(product.target_margin_percent, None)
        target_price = (
            current_cost / (1 - target_margin / 100)
            if current_cost is not None and target_margin is not None and target_margin < 100
            else None
        )
        if profit is None:
            status = "No cost data"
        elif profit > 0:
            status = "Profit"
        elif profit < 0:
            status = "Loss"
        else:
            status = "Break-even"
        total_units_sold += sold
        revenue_total += revenue
        if cost_of_goods is None and sales:
            has_unknown_cost = True
        elif cost_of_goods is not None:
            known_cost_total += cost_of_goods
        if profit is not None:
            profit_total += profit
        latest_sale = max(
            (row.created_at for row in transactions if row.request and row.request.product_id == product.id),
            default=None,
        )
        cutoff = date.today() - timedelta(days=30)
        unsold_30_days = bool(
            remaining > 0 and product.created_at and product.created_at.date() <= cutoff and (
                latest_sale is None or latest_sale.date() < date.today() - timedelta(days=30)
            )
        )
        itemized_query = ProductCosts.query.filter_by(product_id=product.id, farmer_id=farmer_id)
        if start is not None:
            itemized_query = itemized_query.filter(ProductCosts.created_at >= datetime.combine(start, datetime.min.time()))
        for cost in itemized_query.all():
            cost_breakdown[cost.category] += decimal_value(cost.amount)
        rows.append({
            "product": product,
            "revenue": money_value(revenue),
            "units_sold": sold,
            "cost_of_goods": money_value(cost_of_goods) if cost_of_goods is not None else None,
            "profit": money_value(profit) if profit is not None else None,
            "per_unit_profit": money_value(per_unit_profit) if per_unit_profit is not None else None,
            "average_price": money_value(avg_price) if avg_price is not None else None,
            "margin": money_value(margin) if margin is not None else None,
            "markup": money_value(markup) if markup is not None else None,
            "unsold_cost_value": money_value(unsold_cost_value) if unsold_cost_value is not None else None,
            "potential_profit": money_value(potential_profit) if potential_profit is not None else None,
            "break_even_price": money_value(current_cost) if current_cost is not None else None,
            "target_price": money_value(target_price) if target_price is not None else None,
            "status": status,
            "benchmark": _benchmark(product),
            "unsold_30_days": unsold_30_days,
        })

    profit_rows = [row for row in rows if row["profit"] is not None]
    best = max(profit_rows, key=lambda row: row["profit"]) if profit_rows else None
    worst = min(profit_rows, key=lambda row: row["profit"]) if profit_rows else None
    monthly = _monthly_sales(selected_transactions)
    insights = _farmer_insights(rows, monthly, cost_breakdown)
    all_time_units_sold = sum(
        (decimal_value(row.quantity) for row in all_product_transactions), ZERO
    )
    all_original = sum(
        (decimal_value(row["product"].original_quantity or row["product"].quantity) for row in rows),
        ZERO,
    )
    sell_through = all_time_units_sold / all_original * 100 if all_original > 0 else None
    return {
        "rows": rows,
        "period": period,
        "category": category,
        "categories": sorted({row.category for row in Product.query.filter_by(farmer_id=farmer_id).all()}),
        "revenue": money_value(revenue_total),
        "cost_of_goods": money_value(known_cost_total),
        "profit": None if has_unknown_cost else money_value(profit_total),
        "margin": (
            money_value(profit_total / revenue_total * 100)
            if revenue_total > 0 and not has_unknown_cost else None
        ),
        "has_unknown_cost": has_unknown_cost,
        "unknown_cost_products": sum(1 for row in rows if row["status"] == "No cost data"),
        "best": best,
        "worst": worst,
        "monthly": monthly,
        "cost_breakdown": {
            "labels": list(cost_breakdown),
            "values": [float(value) for value in cost_breakdown.values()],
        },
        "chart": {
            "product_labels": [row["product"].product_name for row in rows if row["profit"] is not None],
            "profit_values": [float(row["profit"]) for row in rows if row["profit"] is not None],
            "profit_colors": [
                "#b42318" if row["profit"] is not None and row["profit"] < 0 else "#1b5e20"
                for row in rows if row["profit"] is not None
            ],
            "monthly_labels": [row["label"] for row in monthly],
            "monthly_revenue": [float(row["revenue"]) for row in monthly],
            "monthly_cost": [float(row["cost"]) for row in monthly],
            "monthly_profit": [
                float(row["profit"]) if row["profit"] is not None else None for row in monthly
            ],
            "price_labels": [row["product"].product_name for row in rows if row["break_even_price"] is not None],
            "listed_prices": [
                float(decimal_value(row["product"].price))
                for row in rows if row["break_even_price"] is not None
            ],
            "break_even_prices": [
                float(row["break_even_price"])
                for row in rows if row["break_even_price"] is not None
            ],
            "cost_breakdown": {
                "labels": list(cost_breakdown),
                "values": [float(value) for value in cost_breakdown.values()],
            },
        },
        "insights": insights,
        "sell_through": money_value(sell_through) if sell_through is not None else None,
        "llm_aggregates": {
            "agreed_sales_value": str(money_value(revenue_total)),
            "known_cost_of_goods_sold": str(money_value(known_cost_total)),
            "realized_profit": str(money_value(profit_total)) if not has_unknown_cost else None,
            "units_sold": str(money_value(total_units_sold)),
            "products_with_missing_cost_data": sum(1 for row in rows if row["status"] == "No cost data"),
            "loss_making_products": sum(1 for row in rows if row["status"] == "Loss"),
            "category_cost_totals": {
                key: str(money_value(value)) for key, value in cost_breakdown.items()
            },
            "monthly_net_points": len([row for row in monthly if row["profit"] is not None]),
        },
    }


def _monthly_sales(transactions):
    by_month = defaultdict(lambda: {"revenue": ZERO, "cost": ZERO, "unknown": False})
    for row in transactions:
        if not row.created_at:
            continue
        key = _month(row.created_at.date())
        month = by_month[key]
        month["revenue"] += decimal_value(row.amount)
        if row.product_cost_per_unit is None:
            month["unknown"] = True
        else:
            month["cost"] += decimal_value(row.quantity) * decimal_value(row.product_cost_per_unit)
    return [{
        "date": key,
        "label": key.strftime("%b %Y"),
        "revenue": money_value(data["revenue"]),
        "cost": money_value(data["cost"]),
        "profit": None if data["unknown"] else money_value(data["revenue"] - data["cost"]),
    } for key, data in sorted(by_month.items())]


def _farmer_insights(rows, monthly, cost_breakdown):
    losses = [
        {"product": row["product"].product_name, "amount": row["profit"]}
        for row in rows if row["profit"] is not None and row["profit"] < 0
    ]
    largest_category = (
        max(cost_breakdown, key=cost_breakdown.get) if cost_breakdown else None
    )
    active_months = [row for row in monthly if row["profit"] is not None]
    month_change = None
    trend = "Not enough data yet"
    if len(active_months) >= 3:
        previous, current = active_months[-2:]
        if _shift_month(previous["date"], 1) == current["date"]:
            month_change = money_value(current["profit"] - previous["profit"])
            trend = "Increasing" if month_change > 0 else "Decreasing" if month_change < 0 else "Stable"
    suggestions = []
    for row in rows:
        benchmark = row["benchmark"]
        if (
            row["break_even_price"] is not None
            and benchmark.get("enough_data")
            and row["target_price"] is not None
            and row["target_price"] <= benchmark["median"]
        ):
            suggestions.append({
                "product": row["product"].product_name,
                "low": row["target_price"],
                "high": benchmark["median"],
            })
    return {
        "losses": losses,
        "largest_cost_category": largest_category,
        "month_change": month_change,
        "trend": trend,
        "unsold_30_days": [
            row["product"].product_name for row in rows if row["unsold_30_days"]
        ],
        "price_suggestions": suggestions,
    }
