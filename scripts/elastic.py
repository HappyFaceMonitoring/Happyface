#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from elasticsearch import Elasticsearch
from elasticsearch.helpers import bulk
from requests.auth import AuthBase
import logging
import json
import os

debug = False
if debug:
    # These two lines enable debugging at httplib level (requests->urllib3->http.client)
    # You will see the REQUEST, including HEADERS and DATA, and RESPONSE with HEADERS but without DATA.
    # The only thing missing will be the response.body which is not logged.
    try:
        import http.client as http_client
    except ImportError:
        # Python 2
        import httplib as http_client
    http_client.HTTPConnection.debuglevel = 1
    # You must initialize logging, otherwise you'll not see debug output.
    logging.basicConfig()
    logging.getLogger().setLevel(logging.DEBUG)
    requests_log = logging.getLogger("requests.packages.urllib3")
    requests_log.setLevel(logging.DEBUG)
    requests_log.propagate = True

# the number in the url has to match the db, that is queried, a list of the available db and their ids can be found in
# datasource reference: github.com/example/monitoring
elastic_client = Elasticsearch(
    "https://monitoring.example.org/api/datasources/proxy/8787/_msearch",
    headers={
        "Authorization": f"Bearer {os.getenv('MONITORING_TOKEN')}",
        "Content-type": "application/x-ndjson",
        "Accept": "application/json",
    },
)

# Take the user's parameters and put them into a Python
# dictionary structured like an Elasticsearch query:
# this can be taken directly from the kibana website
query_body = {
    "version": True,
    "size": 1,
    "sort": [{"data.JobType": {"order": "asc", "unmapped_type": "boolean"}}],
    "query": {
        "bool": {
            "must": [
                {"match_all": {}},
                {"match_phrase": {"data.Site": {"query": "SITE"}}},
                {
                    "range": {
                        "data.RecordTime": {
                            "gte": 1571673363564,
                            "lte": 1571674263564,
                            "format": "epoch_millis",
                        }
                    }
                },
            ],
            "must_not": [{"match_phrase": {"data.Status": {"query": "Idle"}}}],
        }
    },
    "_source": {"excludes": []},
    "aggs": {
        "2": {
            "date_histogram": {
                "field": "data.RecordTime",
                "interval": "30s",
                "time_zone": "Europe/Berlin",
                "min_doc_count": 1,
            }
        }
    },
    "stored_fields": ["*"],
    "script_fields": {},
    "docvalue_fields": [
        "data.ChirpLastUpdate",
        "data.CompletionDate",
        "data.DataCollectionDate",
        "data.EnteredCurrentStatus",
        "data.GLIDEIN_ToDie",
        "data.GLIDEIN_ToRetire",
        "data.JobCurrentStartDate",
        "data.JobCurrentStartExecutingDate",
        "data.JobCurrentStartTransferOutputDate",
        "data.JobFinishedHookDone",
        "data.JobLastStartDate",
        "data.JobStartDate",
        "data.LastJobLeaseRenewal",
        "data.LastMatchTime",
        "data.LastRemoteStatusUpdate",
        "data.LastSuspensionTime",
        "data.LastVacateTime",
        "data.MATCH_GLIDEIN_ToDie",
        "data.MATCH_GLIDEIN_ToRetire",
        "data.QDate",
        "data.RecordTime",
        "data.ShadowBday",
        "data.StageInFinish",
        "data.StageInStart",
        "data.metadata.spider_runtime",
        "metadata.event_timestamp",
        "metadata.flume_timestamp",
        "metadata.kafka_timestamp",
        "metadata.timestamp",
    ],
    "highlight": {
        "pre_tags": ["@kibana-highlighted-field@"],
        "post_tags": ["@/kibana-highlighted-field@"],
        "fields": {
            "*": {
                "highlight_query": {
                    "bool": {
                        "must": [
                            {"match_all": {}},
                            {"match_phrase": {"data.Site": {"query": "SITE"}}},
                            {
                                "range": {
                                    "data.RecordTime": {
                                        "gte": 1571673363564,
                                        "lte": 1571674263564,
                                        "format": "epoch_millis",
                                    }
                                }
                            },
                        ],
                        "must_not": [
                            {"match_phrase": {"data.Status": {"query": "Idle"}}}
                        ],
                    }
                }
            }
        },
        "fragment_size": 2147483647,
    },
}
query_body = {
    "size": 0,
    "query": {
        "bool": {
            "must": [
                {"match_all": {}},
                {"match_phrase": {"data.Site": {"query": "SITE"}}},
                {
                    "range": {
                        "data.RecordTime": {
                            "gte": 1573739575920,
                            "lte": 1573825975920,
                            "format": "epoch_millis",
                        }
                    }
                },
            ],
            "must_not": [],
        }
    },
    "_source": {"excludes": []},
    "aggs": {
        "3": {
            "terms": {"field": "data.Status", "size": 20, "order": {"_count": "desc"}},
            "aggs": {
                "4": {
                    "date_histogram": {
                        "field": "data.RecordTime",
                        "interval": "1h",
                        "time_zone": "Europe/Berlin",
                        "min_doc_count": 1,
                    }
                }
            },
        }
    },
}
# from https://stackoverflow.com/questions/28546253/how-to-create-request-body-for-python-elasticsearch-msearch
query_arr = []
# the msearch query must consist of two sperate jsons, one defining the db that ist queried and one for the actual query. The first line only has to be ajusted to the db used.
query_arr.append(
    {
        "search_type": "query_then_fetch",
        "ignore_unavailable": True,
        "index": ["monitoring_raw_metric_*"],
    }
)
query_arr.append(query_body)
request = ""
for each in query_arr:
    request += "%s \n" % json.dumps(each)
# call the client's msearch() method, and have it return results
result = elastic_client.msearch(request)

print(json.dumps(result, indent=4, sort_keys=True))
