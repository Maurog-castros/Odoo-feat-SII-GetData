import re

import requests

ENDPOINT = "https://getcontribuyentes.maurocastro.cl/api/v1/contribuyentes"

REGIONS = dict(zip(
    "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI".split(),
    "CL-TA CL-AN CL-AT CL-CO CL-VS CL-LI CL-ML CL-BI CL-AR CL-LL CL-AI CL-MA CL-RM CL-LR CL-AP CL-NB".split(),
))


def region_code(data):
    homes = [a for a in data.get("addresses") or [] if a.get("type") == "DOMICILIO"]
    if len(homes) == 1:
        region = (homes[0].get("region") or "").strip().upper()
        return REGIONS.get(region.partition(" ")[0])


def normalize(value):
    if not isinstance(value, str):
        return None
    text = value.strip().upper().removeprefix("CL").replace(" ", "")
    if not re.fullmatch(r"(?:[0-9]{1,8}|[0-9]{1,2}(?:\.[0-9]{3}){1,2})-?[0-9K]", text):
        return None
    digits = text.replace(".", "").replace("-", "")
    total = sum(int(n) * (2 + i % 6) for i, n in enumerate(digits[:-1][::-1]))
    if not total or "0K987654321"[total % 11] != digits[-1]:
        return None
    return digits[:-1] + "-" + digits[-1]


def fetch(rut, key):
    response = requests.post(
        ENDPOINT,
        headers={"Authorization": "Bearer " + key}, json={"rut": rut},
        timeout=(4, 12), allow_redirects=False,
    )
    if response.status_code == 404:
        raise ValueError("No se encontró el contribuyente o la ruta de consulta.")
    if response.status_code == 429:
        raise ValueError("Se agotó la cuota de consultas.")
    if response.status_code != 200:
        raise ValueError("La API no pudo completar la consulta.")
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict) or data.get("mock") is not False or normalize(data.get("rut")) != rut:
        raise ValueError("La respuesta no acredita el RUT consultado.")
    return data


def proposals(data):
    values = {"name": data.get("business_name"), "l10n_cl_dte_email": data.get("dte_email")}
    activities = data.get("activities") or []
    if (activities and not data.get("ended_date") and data.get("source") == "SII_NOMINAS_PJ"
            and all(a.get("vat_affected") is True and a.get("tax_category") == "1"
                    for a in activities)):
        values["l10n_cl_sii_taxpayer_type"] = "1"
    choices = list(dict.fromkeys(a["description"].strip() for a in activities if a.get("description")))
    if len(activities) <= 1 and not data.get("activity_choice_required"):
        values["l10n_cl_activity_description"] = data.get("business_activity")
        choices = []
    homes = [a for a in data.get("addresses") or [] if a.get("type") == "DOMICILIO"]
    if len(homes) == 1:
        street, _, extra = (homes[0].get("full_address") or "").partition(", ")
        values.update(street=street, street2=extra, city=homes[0].get("commune"))
    return {k: v.strip() for k, v in values.items() if isinstance(v, str) and v.strip()}, choices
