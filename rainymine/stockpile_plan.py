"""Forward dispatch from mine blocks to one fully blended stockpile and mill."""
from copy import deepcopy
import math

from .acceptance_tools import stockpile_ledger
from .block_schedule import capacity_plan
from .core import finite


def stockpile_plan(model, unit, *, density, cutoff, mining, processing, periods,
                   haul, storage, reclaim, price, recovery, mining_cost,
                   milling_cost, haul_cost, discount, cancel=None):
    """Mine first, then reclaim using the remaining shared haul capacity.

    A mine movement includes hauling each mined tonne once. All above-cutoff
    material goes via the pile. Reclaim incurs an additional movement.
    """
    finite(haul, storage, reclaim, processing, mining, price, recovery, mining_cost,
           milling_cost, haul_cost, discount)
    if (min(haul, storage, reclaim, processing, mining) <= 0 or not 0 <= recovery <= 1 or
            min(price, mining_cost, milling_cost, haul_cost, discount) < 0 or discount > 1):
        raise ValueError("Check capacities, nonnegative costs, recovery and period discount (0–1)")
    limit = min(mining, haul)
    # The base schedule checks strict previous-period precedence and reconciles
    # mined tonnes. Its 'feed' is now pile receipts, not plant throughput.
    plan = capacity_plan(model, unit, density=density, cutoff=cutoff, mining=limit,
                         processing=limit, periods=periods, cancel=cancel)
    moves, closing = [], 0.
    for row in plan["period_balance"]:
        if cancel and cancel():
            raise RuntimeError("Stockpile scheduling cancelled")
        incoming = row["feed_t"]
        peak = closing + incoming
        if peak > storage + 1e-8:
            raise ValueError(f"Period {row['period']}: stockpile requires {peak:,.3f} t before reclaim. "
                             "Reduce mining or increase storage.")
        outgoing = min(peak, processing, reclaim, max(0., haul-row["mined_t"]))
        moves.append(dict(period=row["period"], pile="ROM", received_t=incoming,
                          received_grade=row["feed_grade"] or 0., reclaimed_t=outgoing,
                          capacity_t=storage))
        closing = peak-outgoing

    ledger = stockpile_ledger(moves, unit, processing, haul)
    balances = []
    for mined, stock, mill in zip(plan["period_balance"], ledger["rows"], ledger["periods"]):
        feed = mill["processed_t"]
        moved = mined["mined_t"] + feed
        recovered = mill["contained_metal_t"] * recovery
        revenue = recovered * price
        cost = mining_cost*mined["mined_t"] + feed*milling_cost + moved*haul_cost
        cash = revenue - cost
        present = cash * (1 + discount) ** (-mined["period"])
        finite(recovered, revenue, cost, cash, present)
        if moved > haul + 1e-7:
            raise ValueError("Shared fleet capacity exceeded")
        balances.append(dict(mined, feed_t=feed, feed_grade=mill["feed_grade"],
                             contained_metal_t=mill["contained_metal_t"],
                             received_t=stock["received_t"], closing_t=stock["closing_t"],
                             closing_metal_t=stock["closing_metal_t"], hauled_t=moved,
                             recovered_metal_t=recovered, revenue=revenue, cost=cost,
                             cash_flow=cash, discounted_cash_flow=present))
    for row in plan["rows"]:
        row["to_stockpile_t"] = row.pop("process_tonnes")
    plan.update(period_balance=balances, mining_capacity=mining, processing_capacity=processing,
                algorithm="Mine first, mixed ROM inventory, then reclaim on remaining fleet capacity",
                stockpile=True, haul_capacity=haul, storage_capacity=storage, reclaim_capacity=reclaim,
                closing_t=closing, tonnage_balance_error=ledger["tonnage_balance_error"],
                metal_balance_error_t=ledger["metal_balance_error_t"],
                all_ore_processed=bool(plan["feasible_complete"] and closing < 1e-8),
                discounted_operating_cash_flow=math.fsum(r["discounted_cash_flow"] for r in balances),
                assumptions=dict(metal_price_per_t=price, recovery=recovery, mining_cost_per_t=mining_cost,
                                 milling_cost_per_t=milling_cost, haul_cost_per_movement_t=haul_cost,
                                 end_of_period_discount=discount, capex_tax_terminal_value_included=False))
    return plan


def stockpile_dialog(window):
    from .strata_ui import label
    from .i18n import tr
    model = window.project.workspace.get("block_model")
    if not model:
        raise ValueError(label("Эхлээд блок загвар үүсгэнэ үү.", "Create a block model first."))
    unit = window.project.grade_unit
    scenarios = window.project.workspace.get("haul_scenarios", [])
    default_haul = 30000
    if scenarios:
        default_haul = scenarios[-1]["capacity"]["fleet_tonnes_per_shift"]
    fields = [
        ("density", "Орлуулах нягт т/м³", "Fallback density t/m³", 2.7),
        ("cutoff", "Захын агуулга " + unit, "Cutoff " + unit, 0.5),
        ("periods", "Үеийн тоо", "Periods", 12),
        ("mining", "Олборлолт т/үе", "Mine t/period", 20000),
        ("processing", "Баяжуулалт т/үе", "Mill t/period", 8000),
        ("haul", "Нийт тээвэр т/ээлж", "Shared fleet t/shift", default_haul),
        ("shifts", "Ээлж/үе", "Shifts/period", 1),
        ("storage", "Овоолгын багтаамж т", "Peak storage t", 50000),
        ("reclaim", "Овоолгоос авах т/үе", "Reclaim t/period", 8000),
        ("price", "Металлын үнэ /т", "Price per tonne of metal", 0),
        ("recovery", "Металл авалт 0–1", "Recovery 0–1", 0.9),
        ("mining_cost", "Олборлох зардал /т", "Mining cost/t", 0),
        ("milling_cost", "Баяжуулах зардал /т", "Processing cost/t", 0),
        ("haul_cost", "Тээврийн нэг хөдөлгөөн /т", "Haul cost/t per movement", 0),
        ("discount", "Үеийн хорогдуулалт 0–1", "Discount per period 0–1", 0)]
    title = tr("Овоолгын хуваарь")
    defaults = {label(mn, en): v for _, mn, en, v in fields}
    settings = window.params(title, defaults)
    if not settings:
        return
    params = {k: (int if k in ("periods", "shifts") else float)(settings[label(mn, en)])
              for k, mn, en, _ in fields}
    shifts = params.pop("shifts")
    if shifts <= 0:
        raise ValueError("Shifts > 0")
    rate = params["haul"]
    params["haul"] *= shifts
    snapshot = deepcopy(model)

    def work(cancel):
        plan = stockpile_plan(snapshot, unit, cancel=cancel, **params)
        plan["assumptions"].update(shifts_per_period=shifts, fleet_t_per_shift=rate)
        return plan

    window.launch_task(title, work, lambda result: window.save_plan("stockpile_plan", result))
