"""Motor matemático de Kukulcán: Forma Pluma y Forma Serpiente aleatoria por semilla.

Incluye:
- Regla de margen de corte `-1 día` (por servicios que ejecutan cobro a las 12:00 / 00:00).
- Forma Pluma (`pluma`): división equitativa diaria exacta al centavo.
- Forma Serpiente (`serpiente`): división aleatoria controlada dentro de un rango acotado
  (p. ej. ±22% alrededor del promedio diario, tope ±$65 MXN — para un promedio de ~$57.50
  genera montos entre ~$45 y ~$70 MXN) usando una semilla reproducible (`serpiente_seed`)
  que el usuario puede regenerar en cualquier momento, garantizando que la suma total de
  todos los días sea EXACTAMENTE igual a la meta restante.
- Catálogo de plantillas genéricas por categoría (Streaming, Música, Agua, Luz, Internet, Gas,
  Renta y Comida) libres de marcas comerciales.
"""

from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta
from typing import Any, Optional

BILLING_CYCLES: dict[str, dict[str, Any]] = {
    "diario": {"days": 1, "monthly_factor": 30.0, "freq_rank": 1, "label": "Diaria"},
    "semanal": {"days": 7, "monthly_factor": 30.0 / 7.0, "freq_rank": 2, "label": "Semanal"},
    "quincenal": {"days": 15, "monthly_factor": 2.0, "freq_rank": 3, "label": "Quincenal"},
    "mensual": {"days": 30, "monthly_factor": 1.0, "freq_rank": 4, "label": "Mensual"},
    "bimestral": {"days": 60, "monthly_factor": 0.5, "freq_rank": 5, "label": "Bimestral"},
    "anual": {"days": 365, "monthly_factor": 1.0 / 12.0, "freq_rank": 6, "label": "Anual"},
}

SAVING_FREQUENCIES: dict[str, dict[str, Any]] = {
    "diario": {"days": 1, "label": "Diario"},
    "semanal": {"days": 7, "label": "Semanal"},
    "quincenal": {"days": 15, "label": "Quincenal"},
    "mensual": {"days": 30, "label": "Mensual"},
}

CATEGORIES: dict[str, str] = {
    "renta": "Renta",
    "suscripcion": "Suscripción",
    "servicio": "Servicio",
}

PLAN_MODES: dict[str, str] = {
    "pluma": "Forma Pluma",
    "serpiente": "Forma Serpiente",
}

DAY_SHORT_ES = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
MONTH_SHORT_ES = (
    "", "Ene", "Feb", "Mar", "Abr", "May", "Jun",
    "Jul", "Ago", "Sep", "Oct", "Nov", "Dic",
)

# Plantillas genéricas por categoría (sin marcas comerciales)
MEXICO_SERVICE_TEMPLATES: list[dict[str, Any]] = [
    # Streaming
    {
        "id": "streaming_individual",
        "provider": "Streaming",
        "name": "Streaming Individual",
        "category": "suscripcion",
        "service_subtype": "Streaming",
        "billing_cycle": "mensual",
        "amount": None,
        "subscription_group": "individual",
        "participants_count": 1,
    },
    {
        "id": "streaming_duo",
        "provider": "Streaming",
        "name": "Streaming Dúo",
        "category": "suscripcion",
        "service_subtype": "Streaming",
        "billing_cycle": "mensual",
        "amount": None,
        "subscription_group": "grupal",
        "participants_count": 2,
    },
    {
        "id": "streaming_familiar",
        "provider": "Streaming",
        "name": "Streaming Familiar",
        "category": "suscripcion",
        "service_subtype": "Streaming",
        "billing_cycle": "mensual",
        "amount": None,
        "subscription_group": "grupal",
        "participants_count": 4,
    },
    # Música
    {
        "id": "musica_individual",
        "provider": "Música",
        "name": "Música Individual",
        "category": "suscripcion",
        "service_subtype": "Música",
        "billing_cycle": "mensual",
        "amount": None,
        "subscription_group": "individual",
        "participants_count": 1,
    },
    {
        "id": "musica_duo",
        "provider": "Música",
        "name": "Música Dúo",
        "category": "suscripcion",
        "service_subtype": "Música",
        "billing_cycle": "mensual",
        "amount": None,
        "subscription_group": "grupal",
        "participants_count": 2,
    },
    {
        "id": "musica_familiar",
        "provider": "Música",
        "name": "Música Familiar",
        "category": "suscripcion",
        "service_subtype": "Música",
        "billing_cycle": "mensual",
        "amount": None,
        "subscription_group": "grupal",
        "participants_count": 6,
    },
    # Servicios básicos y hogar
    {
        "id": "srv_agua",
        "provider": "Agua",
        "name": "Agua",
        "category": "servicio",
        "service_subtype": "Agua",
        "billing_cycle": "mensual",
        "amount": None,
        "subscription_group": "individual",
        "participants_count": 1,
    },
    {
        "id": "srv_luz",
        "provider": "Luz",
        "name": "Luz",
        "category": "servicio",
        "service_subtype": "Luz",
        "billing_cycle": "bimestral",
        "amount": None,
        "subscription_group": "individual",
        "participants_count": 1,
    },
    {
        "id": "srv_internet",
        "provider": "Internet",
        "name": "Internet",
        "category": "servicio",
        "service_subtype": "Internet",
        "billing_cycle": "mensual",
        "amount": None,
        "subscription_group": "individual",
        "participants_count": 1,
    },
    {
        "id": "srv_gas",
        "provider": "Gas",
        "name": "Gas",
        "category": "servicio",
        "service_subtype": "Gas",
        "billing_cycle": "mensual",
        "amount": None,
        "subscription_group": "individual",
        "participants_count": 1,
    },
    {
        "id": "renta_mensual",
        "provider": "Renta",
        "name": "Renta",
        "category": "renta",
        "service_subtype": "Vivienda",
        "billing_cycle": "mensual",
        "amount": None,
        "subscription_group": "grupal",
        "participants_count": 2,
    },
    {
        "id": "srv_comida",
        "provider": "Comida",
        "name": "Comida / Despensa",
        "category": "servicio",
        "service_subtype": "Comida",
        "billing_cycle": "semanal",
        "amount": None,
        "subscription_group": "individual",
        "participants_count": 1,
    },
]


def parse_iso_date(value: Optional[str], fallback: Optional[date] = None) -> date:
    base = fallback or date.today()
    if not value:
        return base
    try:
        return datetime.strptime(value.strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return base


def advance_due_date(current_due_str: str, billing_cycle: str) -> str:
    curr = parse_iso_date(current_due_str)
    cycle_info = BILLING_CYCLES.get(billing_cycle, BILLING_CYCLES["mensual"])
    if billing_cycle == "mensual":
        year = curr.year + (1 if curr.month == 12 else 0)
        month = 1 if curr.month == 12 else curr.month + 1
        for day_try in (curr.day, 30, 29, 28):
            try:
                return date(year, month, day_try).isoformat()
            except ValueError:
                continue
    if billing_cycle == "anual":
        try:
            return date(curr.year + 1, curr.month, curr.day).isoformat()
        except ValueError:
            return date(curr.year + 1, curr.month, 28).isoformat()
    return (curr + timedelta(days=int(cycle_info["days"]))).isoformat()


def build_daily_schedule_pluma(remaining_amount: float, effective_days: int) -> list[float]:
    """Calendario equitativo diario (Forma Pluma) exacto al centavo."""
    rem = round(max(0.0, float(remaining_amount)), 2)
    if rem <= 0:
        return []
    n = max(1, int(effective_days))
    if n == 1:
        return [rem]

    total_cents = int(round(rem * 100))
    base_cents = total_cents // n
    extra_cents = total_cents % n
    schedule_cents = [
        base_cents + (1 if idx >= (n - extra_cents) else 0)
        for idx in range(n)
    ]
    return [round(c / 100.0, 2) for c in schedule_cents]


def build_daily_schedule_serpiente(
    remaining_amount: float,
    effective_days: int,
    seed: int = 4207,
    item_salt: int = 0,
) -> list[float]:
    """Calendario aleatorio acotado (Forma Serpiente) basado en semilla.

    Propiedades garantizadas matemáticamente:
    1. Determinista para una misma semilla (`seed`, `item_salt`); al cambiar la semilla el
       usuario obtiene una distribución diaria diferente.
    2. Rango suave acotado alrededor del promedio diario (`±22%`, tope `±$65 MXN`):
       por ejemplo, si el promedio diario es ~$57.50 MXN, los montos diarios oscilan
       en el rango aproximado de $45 a $70 MXN.
    3. Suma exacta garantizada por invariante de suma cero: `sum(schedule) == round(rem, 2)`.
    """
    rem = round(max(0.0, float(remaining_amount)), 2)
    if rem <= 0:
        return []
    n = max(1, int(effective_days))
    if n == 1:
        return [rem]

    total_cents = int(round(rem * 100))
    base_cents = total_cents // n
    extra_cents = total_cents % n

    # Iniciar en equilibrio exacto (invariante: sum(arr) == total_cents)
    arr = [
        base_cents + (1 if idx >= (n - extra_cents) else 0)
        for idx in range(n)
    ]

    # Desviación máxima acotada: ±22% del promedio diario, con tope de ±6500 centavos ($65 MXN)
    avg_cents = total_cents / float(n)
    max_dev_cents = int(round(min(avg_cents * 0.22, 6500.0)))
    if max_dev_cents < 1:
        return [round(c / 100.0, 2) for c in arr]

    low_bound = max(100 if base_cents >= 200 else 1, base_cents - max_dev_cents)
    high_bound = base_cents + max_dev_cents
    if low_bound >= high_bound:
        return [round(c / 100.0, 2) for c in arr]

    # Preferir saltos de $1.00 MXN (100 centavos) cuando el rango lo permite para cifras limpias
    step = 100 if (high_bound - low_bound) >= 400 else (50 if (high_bound - low_bound) >= 150 else 1)

    rng = random.Random((int(seed) & 0x7FFFFFFF) * 100003 + int(item_salt) * 7919)

    iterations = max(12, n * 4)
    for _ in range(iterations):
        i = rng.randrange(n)
        j = rng.randrange(n)
        if i == j:
            continue

        max_add = min(high_bound - arr[i], arr[j] - low_bound)
        max_sub = min(arr[i] - low_bound, high_bound - arr[j])

        max_add_steps = max_add // step
        max_sub_steps = max_sub // step
        if max_add_steps <= 0 and max_sub_steps <= 0:
            continue

        delta_steps = rng.randint(-max_sub_steps, max_add_steps)
        if delta_steps == 0:
            if max_add_steps > 0:
                delta_steps = rng.randint(1, max_add_steps)
            elif max_sub_steps > 0:
                delta_steps = -rng.randint(1, max_sub_steps)

        delta = delta_steps * step
        arr[i] += delta
        arr[j] -= delta

    return [round(c / 100.0, 2) for c in arr]


def _format_day_label(target_date: date, offset: int) -> tuple[str, str]:
    if offset == 0:
        return "Hoy", f"{target_date.day} {MONTH_SHORT_ES[target_date.month]}"
    if offset == 1:
        return "Mañana", f"{target_date.day} {MONTH_SHORT_ES[target_date.month]}"
    return DAY_SHORT_ES[target_date.weekday()], f"{target_date.day} {MONTH_SHORT_ES[target_date.month]}"


def calculate_subscription_metrics(
    subscription: dict[str, Any],
    plan_mode: str = "pluma",
    today: Optional[date] = None,
    serpiente_seed: int = 4207,
) -> dict[str, Any]:
    """Enriquece una suscripción/renta/servicio con Forma Pluma y Forma Serpiente por semilla."""
    ref_today = today or date.today()
    mode = plan_mode if plan_mode in PLAN_MODES else "pluma"
    sub_id_salt = int(subscription.get("id") or 0)

    total_amount = round(max(0.0, float(subscription.get("total_amount", 0.0))), 2)
    saved_amount = round(max(0.0, float(subscription.get("saved_amount", 0.0))), 2)
    participants = max(1, int(subscription.get("participants_count", 1) or 1))

    raw_group = str(subscription.get("subscription_group") or "").strip().lower()
    if raw_group not in ("individual", "grupal"):
        raw_group = "grupal" if participants > 1 else "individual"
    if raw_group == "grupal" and participants < 2:
        participants = 2

    billing_cycle = str(subscription.get("billing_cycle") or "mensual").lower()
    if billing_cycle not in BILLING_CYCLES:
        billing_cycle = "mensual"
    cycle_cfg = BILLING_CYCLES[billing_cycle]

    saving_freq = str(subscription.get("saving_frequency") or "diario").lower()
    if saving_freq not in SAVING_FREQUENCIES:
        saving_freq = "diario"
    freq_cfg = SAVING_FREQUENCIES[saving_freq]

    due_date = parse_iso_date(subscription.get("next_due_date"), fallback=ref_today)
    calendar_days_until_due = (due_date - ref_today).days
    # Regla Kukulcán: restar -1 a la fecha porque muchos servicios cobran a las 12:00
    adjusted_days_until_due = calendar_days_until_due - 1
    effective_cutoff_date = (due_date - timedelta(days=1)).isoformat()

    remaining_amount = round(max(0.0, total_amount - saved_amount), 2)
    surplus_amount = round(max(0.0, saved_amount - total_amount), 2)

    if total_amount > 0:
        progress_percent = round(min(100.0, (saved_amount / total_amount) * 100.0), 1)
    else:
        progress_percent = 100.0

    share_per_person = round(total_amount / participants, 2)

    if remaining_amount <= 0:
        effective_days_for_plan = max(0, adjusted_days_until_due)
        pluma_schedule: list[float] = []
        serpiente_schedule: list[float] = []
        today_pluma = 0.0
        today_serpiente = 0.0
        tomorrow_serpiente = 0.0
        serpiente_min = 0.0
        serpiente_max = 0.0
        periods_remaining = 0
        suggested_contribution = 0.0
        suggested_per_person = 0.0
    else:
        effective_days_for_plan = max(1, adjusted_days_until_due)
        pluma_schedule = build_daily_schedule_pluma(remaining_amount, effective_days_for_plan)
        serpiente_schedule = build_daily_schedule_serpiente(
            remaining_amount,
            effective_days_for_plan,
            seed=serpiente_seed,
            item_salt=sub_id_salt,
        )
        today_pluma = pluma_schedule[0]
        today_serpiente = serpiente_schedule[0]
        tomorrow_serpiente = serpiente_schedule[1] if len(serpiente_schedule) > 1 else 0.0
        serpiente_min = min(serpiente_schedule)
        serpiente_max = max(serpiente_schedule)

        periods_remaining = max(1, math.ceil(effective_days_for_plan / freq_cfg["days"]))
        if saving_freq == "diario":
            suggested_contribution = today_serpiente if mode == "serpiente" else today_pluma
        else:
            suggested_contribution = round(remaining_amount / periods_remaining, 2)
        suggested_per_person = round(suggested_contribution / participants, 2)

    active_schedule = serpiente_schedule if mode == "serpiente" else pluma_schedule
    recommended_today = today_serpiente if mode == "serpiente" else today_pluma
    recommended_today_per_person = round(recommended_today / participants, 2)

    periods_per_cycle = max(1, round(cycle_cfg["days"] / freq_cfg["days"]))
    ideal_periodic_contribution = round(total_amount / periods_per_cycle, 2)
    monthly_equivalent = round(total_amount * cycle_cfg["monthly_factor"], 2)

    if remaining_amount <= 0:
        status = "LISTO"
        status_label = "Cubierto al 100%"
    elif calendar_days_until_due < 0:
        status = "VENCIDO"
        status_label = f"Vencido ({abs(calendar_days_until_due)}d)"
    elif adjusted_days_until_due <= 0:
        status = "URGENTE"
        status_label = "Último día antes de las 12:00"
    elif adjusted_days_until_due <= 3:
        status = "URGENTE"
        status_label = f"{adjusted_days_until_due}d hábiles (-1d)"
    else:
        status = "EN_PROGRESO"
        status_label = f"{adjusted_days_until_due}d restantes (-1d)"

    category_key = str(subscription.get("category") or "suscripcion").lower()
    category_label = CATEGORIES.get(category_key, "Suscripción")
    service_subtype = str(subscription.get("service_subtype") or "").strip()

    if raw_group == "grupal":
        sharing_label = f"{category_label} grupal ({participants})"
    else:
        sharing_label = f"{category_label} individual"

    # Calendario de hasta 14 días próximos
    preview_days: list[dict[str, Any]] = []
    for offset, amt in enumerate(active_schedule[:14]):
        d_obj = ref_today + timedelta(days=offset)
        title_lbl, sub_lbl = _format_day_label(d_obj, offset)
        preview_days.append(
            {
                "day_index": offset + 1,
                "date": d_obj.isoformat(),
                "label": title_lbl,
                "sub_label": sub_lbl,
                "amount": amt,
            }
        )

    return {
        **subscription,
        "subscription_group": raw_group,
        "participants_count": participants,
        "plan_mode": mode,
        "plan_mode_label": PLAN_MODES[mode],
        "category_label": category_label,
        "service_subtype": service_subtype,
        "billing_cycle_label": cycle_cfg["label"],
        "frequency_rank": cycle_cfg["freq_rank"],
        "saving_frequency_label": freq_cfg["label"],
        "sharing_label": sharing_label,
        "total_amount": total_amount,
        "saved_amount": saved_amount,
        "remaining_amount": remaining_amount,
        "surplus_amount": surplus_amount,
        "progress_percent": progress_percent,
        "share_per_person": share_per_person,
        "calendar_days_until_due": calendar_days_until_due,
        "days_until_due": adjusted_days_until_due,
        "effective_days_remaining": effective_days_for_plan,
        "effective_cutoff_date": effective_cutoff_date,
        "recommended_today": recommended_today,
        "recommended_today_per_person": recommended_today_per_person,
        "today_pluma": today_pluma,
        "today_serpiente": today_serpiente,
        "tomorrow_serpiente": tomorrow_serpiente,
        "serpiente_min": serpiente_min,
        "serpiente_max": serpiente_max,
        "schedule_preview": preview_days,
        "schedule_total_check": round(sum(active_schedule), 2),
        "periods_remaining": periods_remaining,
        "suggested_contribution": suggested_contribution,
        "suggested_per_person": suggested_per_person,
        "ideal_periodic_contribution": ideal_periodic_contribution,
        "monthly_equivalent": monthly_equivalent,
        "status": status,
        "status_label": status_label,
        "is_shared": raw_group == "grupal",
    }


def rank_subscriptions(
    subscriptions: list[dict[str, Any]],
    criterion: str = "mas_caras",
) -> list[dict[str, Any]]:
    items = list(subscriptions)
    crit = (criterion or "mas_caras").strip().lower()
    if crit == "mas_frecuentes":
        items.sort(key=lambda s: (s.get("frequency_rank", 99), -s.get("monthly_equivalent", 0.0)))
    elif crit == "mas_proximas":
        items.sort(key=lambda s: (s.get("days_until_due", 9999), -s.get("remaining_amount", 0.0)))
    elif crit == "menor_avance":
        items.sort(key=lambda s: (s.get("progress_percent", 0.0), -s.get("remaining_amount", 0.0)))
    else:
        items.sort(key=lambda s: (-s.get("monthly_equivalent", 0.0), -s.get("total_amount", 0.0)))
    return items


def calculate_global_summary(
    enriched_subscriptions: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
    historical_deposits_total: float = 0.0,
    plan_mode: str = "pluma",
    paid_today_total: float = 0.0,
    serpiente_seed: int = 4207,
) -> dict[str, Any]:
    """Construye métricas globales, carrusel de días siguientes y separación Individual vs Grupal."""
    mode = plan_mode if plan_mode in PLAN_MODES else "pluma"

    total_saved_active = round(sum(s["saved_amount"] for s in enriched_subscriptions), 2)
    total_target_active = round(sum(s["total_amount"] for s in enriched_subscriptions), 2)
    total_remaining_active = round(sum(s["remaining_amount"] for s in enriched_subscriptions), 2)
    total_monthly_equivalent = round(sum(s["monthly_equivalent"] for s in enriched_subscriptions), 2)

    recommended_today_pluma = round(sum(s["today_pluma"] for s in enriched_subscriptions), 2)
    recommended_today_serpiente = round(sum(s["today_serpiente"] for s in enriched_subscriptions), 2)
    tomorrow_serpiente_total = round(sum(s["tomorrow_serpiente"] for s in enriched_subscriptions), 2)

    recommended_today_active = (
        recommended_today_serpiente if mode == "serpiente" else recommended_today_pluma
    )
    my_recommended_today_active = round(
        sum(float(s.get("recommended_today_per_person") or 0.0) for s in enriched_subscriptions),
        2,
    )

    total_saved_to_date = round(max(total_saved_active, float(historical_deposits_total or 0.0)), 2)

    if total_target_active > 0:
        global_progress_percent = round(
            min(100.0, (total_saved_active / total_target_active) * 100.0), 1
        )
    else:
        global_progress_percent = 0.0

    ready_count = sum(1 for s in enriched_subscriptions if s["status"] == "LISTO")

    # Carrusel de próximos días (Hoy, Mañana, ... hasta 14 días) sumando todos los pagos activos
    daily_carousel: list[dict[str, Any]] = []
    max_len = max((len(s.get("schedule_preview", [])) for s in enriched_subscriptions), default=0)
    for idx in range(min(14, max_len)):
        day_sum = 0.0
        day_label = ""
        day_sub_label = ""
        day_date = ""
        contributing_items = 0
        for s in enriched_subscriptions:
            prev = s.get("schedule_preview", [])
            if idx < len(prev):
                val = float(prev[idx]["amount"])
                if val > 0:
                    day_sum += val
                    contributing_items += 1
                if not day_label:
                    day_label = prev[idx]["label"]
                    day_sub_label = prev[idx].get("sub_label", "")
                    day_date = prev[idx]["date"]
        daily_carousel.append(
            {
                "day_index": idx + 1,
                "label": day_label,
                "sub_label": day_sub_label,
                "date": day_date,
                "amount": round(day_sum, 2),
                "items_count": contributing_items,
            }
        )

    # Separación explícita: Cuenta Individual vs Cuenta Grupal
    indiv_items = [s for s in enriched_subscriptions if s.get("subscription_group") != "grupal"]
    group_items = [s for s in enriched_subscriptions if s.get("subscription_group") == "grupal"]

    def _group_stats(items: list[dict[str, Any]]) -> dict[str, Any]:
        saved = round(sum(i["saved_amount"] for i in items), 2)
        target = round(sum(i["total_amount"] for i in items), 2)
        monthly = round(sum(i["monthly_equivalent"] for i in items), 2)
        weekly = round(monthly * 7.0 / 30.0, 2)
        rec_today = round(
            sum(i["today_serpiente"] if mode == "serpiente" else i["today_pluma"] for i in items),
            2,
        )
        my_rec_today = round(
            sum(float(i.get("recommended_today_per_person") or 0.0) for i in items),
            2,
        )
        return {
            "count": len(items),
            "pending_count": sum(1 for i in items if i["status"] != "LISTO"),
            "saved_amount": saved,
            "target_amount": target,
            "remaining_amount": round(max(0.0, target - saved), 2),
            "monthly_equivalent": monthly,
            "weekly_equivalent": weekly,
            "recommended_today": rec_today,
            "my_recommended_today": my_rec_today,
            "progress_percent": round(min(100.0, (saved / target) * 100.0), 1) if target > 0 else 0.0,
        }

    by_category: dict[str, dict[str, Any]] = {}
    for cat_key, cat_label in CATEGORIES.items():
        items = [s for s in enriched_subscriptions if s.get("category") == cat_key]
        saved = round(sum(i["saved_amount"] for i in items), 2)
        target = round(sum(i["total_amount"] for i in items), 2)
        by_category[cat_key] = {
            "label": cat_label,
            "count": len(items),
            "saved_amount": saved,
            "target_amount": target,
            "remaining_amount": round(max(0.0, target - saved), 2),
        }

    account_totals: list[dict[str, Any]] = []
    for acc in accounts:
        acc_id = acc["id"]
        linked = [s for s in enriched_subscriptions if s.get("destination_account_id") == acc_id]
        saved = round(sum(i["saved_amount"] for i in linked), 2)
        target = round(sum(i["total_amount"] for i in linked), 2)
        clabe = acc.get("clabe") or ""
        last4 = acc.get("card_last4") or ""
        is_bank_linked = bool(acc.get("is_bank_linked") or clabe or last4)
        if len(clabe) >= 4:
            masked_number = f"CLABE •••• {clabe[-4:]}"
        elif last4:
            masked_number = f"Tarjeta •••• {last4}"
        else:
            masked_number = "Sin cuenta bancaria vinculada"
        account_totals.append(
            {
                "account_id": acc_id,
                "alias": acc["alias"],
                "account_scope": acc.get("account_scope") or "individual",
                "bank_name": acc.get("bank_name") or "Sin banco vinculado",
                "card_type": acc.get("card_type") or "fondo_codi",
                "card_color": acc.get("card_color") or "jade",
                "holder_name": acc["holder_name"],
                "masked_clabe": masked_number,
                "is_bank_linked": is_bank_linked,
                "codi_status": acc.get("codi_status", "PENDING_LINK"),
                "items_count": len(linked),
                "saved_amount": saved,
                "target_amount": target,
            }
        )

    return {
        "plan_mode": mode,
        "plan_mode_label": PLAN_MODES[mode],
        "serpiente_seed": int(serpiente_seed),
        "total_saved_to_date": total_saved_to_date,
        "total_saved_current_cycle": total_saved_active,
        "total_target_current_cycle": total_target_active,
        "total_remaining_current_cycle": total_remaining_active,
        "recommended_today": recommended_today_active,
        "my_recommended_today": my_recommended_today_active,
        "recommended_today_pluma": recommended_today_pluma,
        "recommended_today_serpiente": recommended_today_serpiente,
        "tomorrow_serpiente": tomorrow_serpiente_total,
        "paid_today_total": round(float(paid_today_total or 0.0), 2),
        "daily_carousel": daily_carousel,
        "wave_6_days": daily_carousel[:6],
        "global_progress_percent": global_progress_percent,
        "total_monthly_equivalent": total_monthly_equivalent,
        "total_weekly_equivalent": round(total_monthly_equivalent * 7.0 / 30.0, 2),
        "subscriptions_count": len(enriched_subscriptions),
        "ready_subscriptions_count": ready_count,
        "pending_subscriptions_count": max(0, len(enriched_subscriptions) - ready_count),
        "individual_account_summary": _group_stats(indiv_items),
        "grupal_account_summary": _group_stats(group_items),
        "by_category": by_category,
        "by_account": account_totals,
    }
