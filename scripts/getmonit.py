"""Standalone CMS MONIT Grafana API example, not used by runtime services.

Requires MONITORING_TOKEN.
"""

import json
import logging
import os

import requests

DBDICT = {
    "WEB": 8973,
    "web-k8s": 8488,
    "web-prometheus": 9041,
    "es": 8983,
    "monitoring": 8983,
    "es-relvals": 9015,
    "monitoring_condor_jobs": 7668,
    "monitoring_jobs": 8978,
    "monitoring_quotas": 9003,
    "monitoring_condor": 8787,
    "monitoring_es_condor": 9014,
    "monitoring_es_condor_tasks": 9039,
    "monitoring_es_tools": 9040,
    "monitoring_idb_alarms": 8528,
    "monitoring_idb_availability": 9107,
    "monitoring_idb": 7731,
    "monitoring_idb_databases": 8530,
    "monitoring_idb_eos": 8531,
    "monitoring_idb_kpis": 8532,
    "monitoring_idb_monitoring": 9109,
    "monitoring_idb_rebus": 9115,
    "monitoring_idb_transfers": 8035,
    "monitoring_kpi": 8533,
    "monitoring_production": 7731,
    "monitoring_workflow_2": 9113,
    "monitoring_workflow": 7617,
    "monitoring_workflow_qa": 8429,
    "Scheduler": 8980,
    "SI": 8993,
    "Worker": 8981,
    "Archive": 7572,
}


def build_request(dbname, query, token, debug=False):
    if debug:
        # Enable verbose HTTP logging, including sensitive request headers.
        import http.client as http_client

        http_client.HTTPConnection.debuglevel = 1
        # You must initialize logging, otherwise you'll not see debug output.
        logging.basicConfig()
        logging.getLogger().setLevel(logging.DEBUG)
        requests_log = logging.getLogger("requests.packages.urllib3")
        requests_log.setLevel(logging.DEBUG)
        requests_log.propagate = True
    db_id = DBDICT.get(dbname, 0)
    headers = {"Authorization": "Bearer {}".format(token)}
    uri = "https://monitoring.example.org/api/datasources/proxy/{}/query?db={}&q={}".format(
        db_id, dbname, query
    )
    response = requests.get(uri, headers=headers)
    return json.loads(response.text)


dbname = "monitoring_production"
token = os.getenv("MONITORING_TOKEN")
query = "SELECT SUM(wavg_count) FROM long.condor_1h where time > now() - 24h and Site='SITE' and Status='Running' GROUP BY time(1h),JobType"
command = build_request(dbname, query, token)
print(command)
