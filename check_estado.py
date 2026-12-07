"""Chequeo semanal de que todo el monitor de River ande.

Revisa:
- que la Oracle siga corriendo el monitor de entradas (estado en Supabase actualizado hace poco),
- que el monitor de partidos de GitHub siga corriendo (idem),
- que los workflows programados esten activos y su ultima corrida haya salido bien.

Si algo falla manda un mail con el detalle; si esta todo bien no manda nada.
"""
import os
from datetime import datetime, timedelta, timezone

import requests

from monitor_river_entradas import SUPABASE_URL, _supabase_headers, log, send_email

REPO = os.environ.get("GITHUB_REPOSITORY", "pablofernandez1983-cyber/river-tickets-monitor")
GH_TOKEN = os.environ.get("GITHUB_TOKEN", "")

# key en automation_state -> (descripcion, antiguedad maxima tolerada)
ESTADOS = {
    "river_tickets_entradas": ("Monitor de entradas (Oracle, cada 5 min)", timedelta(hours=2)),
    "river_partidos": ("Monitor de partidos (GitHub, cada 3 h)", timedelta(hours=24)),
}
WORKFLOWS = ["check.yml", "health_check.yml", "partidos.yml"]


def revisar_estados(problemas: list) -> None:
    r = requests.get(
        f"{SUPABASE_URL}/rest/v1/automation_state",
        params={"select": "key,updated_at", "key": f"in.({','.join(ESTADOS)})"},
        headers=_supabase_headers(),
        timeout=30,
    )
    r.raise_for_status()
    vistos = {row["key"]: row["updated_at"] for row in r.json()}
    ahora = datetime.now(timezone.utc)
    for key, (desc, maximo) in ESTADOS.items():
        if key not in vistos:
            problemas.append(f"{desc}: no hay estado guardado en Supabase.")
            continue
        ultimo = datetime.fromisoformat(vistos[key])
        if ahora - ultimo > maximo:
            horas = (ahora - ultimo).total_seconds() / 3600
            problemas.append(f"{desc}: no corre hace {horas:.0f} h (ultima vez {ultimo:%d/%m %H:%M} UTC).")


def revisar_workflows(problemas: list) -> None:
    h = {"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json"}
    for wf in WORKFLOWS:
        base = f"https://api.github.com/repos/{REPO}/actions/workflows/{wf}"
        info = requests.get(base, headers=h, timeout=30)
        if info.status_code != 200:
            problemas.append(f"Workflow {wf}: no se pudo consultar ({info.status_code}).")
            continue
        if info.json().get("state") != "active":
            problemas.append(f"Workflow {wf}: esta {info.json().get('state')} (apagado).")
        runs = requests.get(f"{base}/runs", headers=h, params={"per_page": 1, "status": "completed"}, timeout=30)
        runs.raise_for_status()
        lista = runs.json().get("workflow_runs", [])
        if lista and lista[0]["conclusion"] != "success":
            problemas.append(f"Workflow {wf}: la ultima corrida termino en '{lista[0]['conclusion']}' ({lista[0]['html_url']}).")


def main() -> None:
    problemas: list = []
    for chequeo in (revisar_estados, revisar_workflows):
        try:
            chequeo(problemas)
        except Exception as e:  # noqa: BLE001
            problemas.append(f"Error corriendo {chequeo.__name__}: {e}")
    if problemas:
        cuerpo = "El chequeo semanal del monitor de River encontro esto:\n\n- " + "\n- ".join(problemas)
        log(cuerpo)
        send_email("[River monitor] Algo no anda", cuerpo)
    else:
        log("Chequeo semanal: todo OK.")


if __name__ == "__main__":
    main()
