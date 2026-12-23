const API_BASE = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000';

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err.detail) message = typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail);
    } catch {
      // keep default HTTP message
    }
    throw new Error(message);
  }
  return res.json();
}

export function fetchReviewerToken(username = 'balamurugan_reviewer') {
  return request('/auth/reviewer-token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username }),
  });
}

export function listPolicies() {
  return request('/policies');
}

export function listClaims() {
  return request('/claims');
}

export function uploadClaim(policyId, files) {
  const form = new FormData();
  form.append('policy_id', policyId);
  form.append('hospital_bill', files.hospital_bill);
  if (files.discharge_summary) form.append('discharge_summary', files.discharge_summary);
  if (files.id_proof) form.append('id_proof', files.id_proof);
  return request('/claims/upload', { method: 'POST', body: form });
}

export function loadDemoSample(sampleId) {
  return request('/claims/demo-sample', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ sample_id: sampleId }),
  });
}

export function runClaimReview(claimCode) {
  return request(`/claims/${claimCode}/review`, { method: 'POST' });
}

export function getClaimDetail(claimCode) {
  return request(`/claims/${claimCode}`);
}

export function submitDecision(claimCode, payload, token) {
  return request(`/claims/${claimCode}/decision`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payload),
  });
}

export function getPdfUrl(claimCode, docType, download = false) {
  return `${API_BASE}/claims/${claimCode}/files/${docType}${download ? '?download=1' : ''}`;
}

export function getDocPages(claimCode, docType) {
  return request(`/claims/${claimCode}/files/${docType}/pages`);
}

export function getPageImageUrl(claimCode, docType, pageNumber) {
  return `${API_BASE}/claims/${claimCode}/files/${docType}/page/${pageNumber}`;
}

export function getDemoZipUrl(sampleId) {
  return `${API_BASE}/claims/demo-sample/${sampleId}/zip`;
}
