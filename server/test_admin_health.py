from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient

from admin_app import create_admin


def test_admin_health_reports_database_outage_without_details(tmp_path):
    store=SimpleNamespace(connect=Mock(side_effect=OSError('synthetic database outage')))
    response=TestClient(create_admin(store,tmp_path)).get('/health')
    assert response.status_code==503
    assert response.json()=={'status':'not_ready','service':'document-admin'}
    assert 'synthetic' not in response.text
