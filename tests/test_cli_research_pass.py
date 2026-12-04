"""Explicit offline CLI scope renewal; no provider/RPC request or timestamp refresh."""
import json
from pathlib import Path
import subprocess
import sys
from token_thesis.store import Store
from test_service import research, MINT


def test_cli_new_research_pass_preserves_market_and_history(tmp_path):
    service = research(tmp_path)
    a = service.analyze(MINT, fetch_sources=False)
    annotated = service.save_thesis(a['id'], 'A historical interpretation, not a new observation.', ['token'])
    command = [sys.executable, '-m', 'token_thesis.cli', '--env-file', str(tmp_path/'absent.env'),
               '--state-dir', str(tmp_path), 'begin-research-pass', annotated['id'],
               '--purpose', 'Reassess the documented weekly changes']
    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    renewed = json.loads(result.stdout)
    assert renewed['id'] != annotated['id']
    assert renewed['research_pass']['previous_analysis_id'] == annotated['id']
    assert renewed['research_pass']['previous_root_id'] != renewed['research_pass']['root_id']
    assert renewed['research_budget']['attempts_used'] == 0
    assert renewed['market_observed_at'] == annotated['market_observed_at']
    assert renewed['metrics'] == annotated['metrics']
    assert renewed['previous_assessment']['text'] == annotated['assessment']['text']
    assert renewed['assessment_review'] == 'requires_agent_review'
    assert renewed['research_status']['status'] == 'incomplete'
    assert Store(tmp_path).load(annotated['id']) == annotated
    assert Store(tmp_path).load(renewed['id']) == renewed


def test_cli_refuses_unexplained_budget_renewal_without_saving(tmp_path):
    a = research(tmp_path).analyze(MINT, fetch_sources=False)
    before = Store(tmp_path).list()
    result = subprocess.run([sys.executable, '-m', 'token_thesis.cli', '--env-file', str(tmp_path/'absent.env'),
        '--state-dir', str(tmp_path), 'begin-research-pass', a['id'], '--purpose', 'retry'],
        capture_output=True, text=True, timeout=15)
    assert result.returncode != 0
    assert Store(tmp_path).list() == before
