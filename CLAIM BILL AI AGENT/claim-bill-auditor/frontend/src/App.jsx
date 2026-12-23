import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileText,
  ListChecks,
  PlayCircle,
  ShieldCheck,
  Sparkles,
  UploadCloud,
  XCircle,
} from 'lucide-react';
import {
  fetchReviewerToken,
  getClaimDetail,
  getDemoZipUrl,
  getDocPages,
  getPageImageUrl,
  getPdfUrl,
  listClaims,
  listPolicies,
  loadDemoSample,
  runClaimReview,
  submitDecision,
  uploadClaim,
} from './api';

const DECISION_LABELS = {
  approve: 'Approve',
  partial_approve: 'Partial Approve',
  reject: 'Reject',
  needs_info: 'Needs Info',
};

const DEMO_CARDS = [
  {
    id: 'CLM-DEV-003',
    title: 'Duplicate Lab + Non-Payable Gloves',
    policy: 'POL-CARESHIELD-2026',
    tag: 'Partial Approve',
  },
  {
    id: 'CLM-DEV-004',
    title: 'Deluxe Room Rent Sub-Limit Breach',
    policy: 'POL-CARESHIELD-2026',
    tag: 'Proportional Cut',
  },
  {
    id: 'CLM-HELD-002',
    title: 'Scanned Image Bill (OCR Fallback)',
    policy: 'POL-MEDIGUARD-2026',
    tag: 'OCR + Co-pay',
  },
];

function DecisionBadge({ decision }) {
  if (!decision) return <span className="badge badge-neutral">Pending</span>;
  const cls =
    decision === 'approve'
      ? 'badge-green'
      : decision === 'partial_approve'
      ? 'badge-amber'
      : decision === 'reject'
      ? 'badge-red'
      : 'badge-blue';
  return <span className={`badge ${cls}`}>{DECISION_LABELS[decision] || decision}</span>;
}

export default function App() {
  const [view, setView] = useState('list'); // 'list' | 'upload' | 'detail'
  const [token, setToken] = useState('');
  const [reviewerName, setReviewerName] = useState('');
  const [policies, setPolicies] = useState([]);
  const [claims, setClaims] = useState([]);
  const [selectedClaim, setSelectedClaim] = useState(null);
  const [activeDoc, setActiveDoc] = useState('hospital_bill');
  const [docPageCount, setDocPageCount] = useState(1);
  const [docLoading, setDocLoading] = useState(false);
  const [activeClause, setActiveClause] = useState(null);
  const [loading, setLoading] = useState(false);
  const [statusMessage, setStatusMessage] = useState('');
  const [error, setError] = useState('');

  // Upload form state
  const [policyId, setPolicyId] = useState('');
  const [billFile, setBillFile] = useState(null);
  const [summaryFile, setSummaryFile] = useState(null);
  const [idFile, setIdFile] = useState(null);

  // Override / re-open state
  const [overrideOpen, setOverrideOpen] = useState(false);
  const [overrideDecision, setOverrideDecision] = useState('approve');
  const [overrideReason, setOverrideReason] = useState('');
  const [editFinalized, setEditFinalized] = useState(false);

  async function loadInitial() {
    try {
      setError('');
      const [pols, cls] = await Promise.all([listPolicies(), listClaims()]);
      setPolicies(pols);
      setClaims(cls);
      if (pols.length > 0 && !policyId) setPolicyId(pols[0].policy_id);
    } catch (err) {
      setError(`Backend not reachable: ${err.message}`);
    }
  }

  useEffect(() => {
    loadInitial();
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function loadPages() {
      if (!selectedClaim?.claim_code || !activeDoc) return;
      setDocLoading(true);
      try {
        const res = await getDocPages(selectedClaim.claim_code, activeDoc);
        if (!cancelled) setDocPageCount(res.page_count || 1);
      } catch {
        if (!cancelled) setDocPageCount(1);
      } finally {
        if (!cancelled) setDocLoading(false);
      }
    }
    loadPages();
    return () => {
      cancelled = true;
    };
  }, [selectedClaim?.claim_code, activeDoc]);

  async function handleReviewerSignIn() {
    try {
      const res = await fetchReviewerToken('balamurugan');
      setToken(res.access_token);
      setReviewerName(res.username);
      setError('');
    } catch (err) {
      setError(err.message);
    }
  }

  async function openClaim(claimCode) {
    setLoading(true);
    setError('');
    setActiveClause(null);
    setOverrideOpen(false);
    setEditFinalized(false);
    try {
      const detail = await getClaimDetail(claimCode);
      setSelectedClaim(detail);
      setActiveDoc(detail.documents?.[0] || 'hospital_bill');
      setView('detail');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleUploadAndReview(e) {
    e.preventDefault();
    if (!policyId || !billFile) {
      setError('Select a policy and attach the Hospital Bill PDF.');
      return;
    }
    setLoading(true);
    setError('');
    try {
      setStatusMessage('Uploading claim documents...');
      const uploaded = await uploadClaim(policyId, {
        hospital_bill: billFile,
        discharge_summary: summaryFile,
        id_proof: idFile,
      });

      setStatusMessage('Running LangGraph audit (Extract -> Rules -> Hybrid RAG -> Citation Check)...');
      await runClaimReview(uploaded.claim_code);
      await loadInitial();
      await openClaim(uploaded.claim_code);
      setBillFile(null);
      setSummaryFile(null);
      setIdFile(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
      setStatusMessage('');
    }
  }

  async function handleDemoSample(sampleId) {
    setLoading(true);
    setError('');
    try {
      setStatusMessage(`Loading sample ${sampleId} and running ClaimPilot audit...`);
      const created = await loadDemoSample(sampleId);
      await runClaimReview(created.claim_code);
      await loadInitial();
      await openClaim(created.claim_code);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
      setStatusMessage('');
    }
  }

  async function handleDecision(action) {
    if (!selectedClaim) return;
    let authToken = token;
    if (!authToken) {
      const res = await fetchReviewerToken('balamurugan');
      authToken = res.access_token;
      setToken(authToken);
      setReviewerName(res.username);
    }
    setLoading(true);
    setError('');
    try {
      await submitDecision(
        selectedClaim.claim_code,
        action === 'override'
          ? { action: 'override', final_decision: overrideDecision, reason: overrideReason }
          : { action: 'approve', reason: 'Reviewer approved AI recommendation.' },
        authToken
      );
      setOverrideOpen(false);
      setOverrideReason('');
      setEditFinalized(false);
      await loadInitial();
      await openClaim(selectedClaim.claim_code);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function handleDownloadReport() {
    if (!selectedClaim) return;
    const blob = new Blob([JSON.stringify(selectedClaim, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${selectedClaim.claim_code}_audit_report.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const review = selectedClaim?.review;
  const payout = review?.payout;
  const claimData = selectedClaim?.claim_data;
  const traceSteps = review?.trace_steps || [];
  const clauseMap = Object.fromEntries(
    (selectedClaim?.retrieved_clauses || []).map((c) => [c.clause_id, c])
  );

  // Map deductions by line_id so the extracted line-items table highlights cut rows.
  const lineDeductionMap = {};
  for (const d of payout?.deductions || []) {
    if (d.line_id != null) {
      lineDeductionMap[d.line_id] = (lineDeductionMap[d.line_id] || 0) + d.deducted_amount;
    }
  }

  const isFinalized = selectedClaim?.status === 'approved' || selectedClaim?.status === 'overridden';
  const latestHumanLog = [...(selectedClaim?.audit_logs || [])]
    .reverse()
    .find((l) => l.action === 'approve' || l.action === 'override');

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <ShieldCheck size={22} className="brand-icon" />
          <div>
            <strong>ClaimPilot</strong>
            <span>Neuro-Symbolic Claim Reviewer</span>
          </div>
        </div>

        <nav className="nav-tabs">
          <button className={view === 'list' ? 'active' : ''} onClick={() => setView('list')}>
            <ListChecks size={16} /> Claims Queue ({claims.length})
          </button>
          <button className={view === 'upload' ? 'active' : ''} onClick={() => setView('upload')}>
            <UploadCloud size={16} /> Upload &amp; Audit
          </button>
        </nav>

        <div className="auth-box">
          {token ? (
            <span className="pill-ok">Reviewer: {reviewerName}</span>
          ) : (
            <button className="btn-secondary" onClick={handleReviewerSignIn}>
              Sign In as Reviewer
            </button>
          )}
        </div>
      </header>

      {error && (
        <div className="banner banner-error">
          <AlertTriangle size={16} /> {error}
        </div>
      )}
      {statusMessage && <div className="banner banner-info">{statusMessage}</div>}

      <main className="main-content">
        {view === 'list' && (
          <section className="card">
            <div className="card-header">
              <h2>Submitted Claims</h2>
              <button className="btn-primary" onClick={() => setView('upload')}>
                + New Claim Audit
              </button>
            </div>
            {claims.length === 0 ? (
              <p className="muted">No claims uploaded yet. Click &ldquo;+ New Claim Audit&rdquo; or try a 1-click sample.</p>
            ) : (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Claim Code</th>
                    <th>Policy</th>
                    <th>Workflow Status</th>
                    <th>AI Decision</th>
                    <th>Approved Payout</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {claims.map((c) => (
                    <tr key={c.claim_code}>
                      <td className="mono">{c.claim_code}</td>
                      <td className="mono">{c.policy_id}</td>
                      <td>
                        <span className={`status-pill status-${c.status}`}>{c.status}</span>
                      </td>
                      <td><DecisionBadge decision={c.decision} /></td>
                      <td className="mono">
                        {c.approved_payout != null ? `INR ${c.approved_payout.toLocaleString()}` : '—'}
                      </td>
                      <td>
                        <button className="btn-secondary" onClick={() => openClaim(c.claim_code)}>
                          Inspect
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        )}

        {view === 'upload' && (
          <div className="upload-grid">
            <section className="card">
              <h2>Upload Claim Bundle for AI Audit</h2>
              <p className="muted">
                Select an ingested policy and upload the hospital bill PDF (plus discharge summary and ID proof).
              </p>
              <form onSubmit={handleUploadAndReview} className="upload-form">
                <label>
                  Insurance Policy
                  <select value={policyId} onChange={(e) => setPolicyId(e.target.value)} required>
                    {policies.map((p) => (
                      <option key={p.policy_id} value={p.policy_id}>
                        {p.policy_id} — {p.name}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  Hospital Bill PDF (Required)
                  <input type="file" accept="application/pdf" onChange={(e) => setBillFile(e.target.files?.[0] || null)} required />
                </label>

                <label>
                  Discharge Summary PDF (Optional — omit to test missing-doc check)
                  <input type="file" accept="application/pdf" onChange={(e) => setSummaryFile(e.target.files?.[0] || null)} />
                </label>

                <label>
                  ID Proof PDF (Optional)
                  <input type="file" accept="application/pdf" onChange={(e) => setIdFile(e.target.files?.[0] || null)} />
                </label>

                <button type="submit" className="btn-primary" disabled={loading}>
                  {loading ? 'Auditing Claim...' : 'Upload & Run ClaimPilot Review'}
                </button>
              </form>
            </section>

            <section className="card">
              <div className="demo-header">
                <Sparkles size={18} className="brand-icon" />
                <h2>1-Click Sample Claims</h2>
              </div>
              <p className="muted">
                Test the full LangGraph pipeline immediately using built-in synthetic hospital bills.
              </p>
              <div className="demo-list">
                {DEMO_CARDS.map((demo) => (
                  <div key={demo.id} className="demo-card">
                    <div>
                      <div className="demo-meta">
                        <span className="mono">{demo.id}</span>
                        <span className="badge badge-blue">{demo.tag}</span>
                      </div>
                      <strong>{demo.title}</strong>
                      <div className="mono muted">{demo.policy}</div>
                    </div>
                    <div className="demo-actions">
                      <button
                        className="btn-primary"
                        disabled={loading}
                        onClick={() => handleDemoSample(demo.id)}
                      >
                        <PlayCircle size={15} /> Run Demo
                      </button>
                      <a
                        className="btn-secondary"
                        href={getDemoZipUrl(demo.id)}
                        download={`${demo.id}_sample_pdfs.zip`}
                        title="Optional: download sample PDFs to test manual upload"
                      >
                        <Download size={14} /> Sample ZIP
                      </a>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          </div>
        )}

        {view === 'detail' && selectedClaim && (
          <section className="split-layout">
            {/* Left Side: Pictorial Source Document Viewer (renders PDF pages as PNG images—no auto-download!) */}
            <div className="card pdf-pane">
              <div className="doc-toolbar">
                <div className="doc-tabs">
                  {(selectedClaim.documents || []).map((doc) => (
                    <button
                      key={doc}
                      className={activeDoc === doc ? 'active' : ''}
                      onClick={() => setActiveDoc(doc)}
                    >
                      <FileText size={14} /> {doc.replace('_', ' ')}
                    </button>
                  ))}
                </div>
                <a
                  className="btn-secondary"
                  href={getPdfUrl(selectedClaim.claim_code, activeDoc, true)}
                  download={`${selectedClaim.claim_code}_${activeDoc}.pdf`}
                  title="Optional: download this PDF"
                >
                  <Download size={14} /> PDF
                </a>
              </div>

              <div className="doc-pages-viewer">
                {docLoading ? (
                  <p className="muted" style={{ padding: '1rem' }}>Rendering document pages...</p>
                ) : (
                  Array.from({ length: docPageCount }, (_, i) => i + 1).map((pageNum) => (
                    <div key={`${activeDoc}-${pageNum}`} className="doc-page-card">
                      <div className="doc-page-label mono">
                        {activeDoc.replace('_', ' ')} • Page {pageNum} of {docPageCount}
                      </div>
                      <img
                        src={getPageImageUrl(selectedClaim.claim_code, activeDoc, pageNum)}
                        alt={`${activeDoc} page ${pageNum}`}
                        className="doc-page-img"
                      />
                    </div>
                  ))
                )}
              </div>
            </div>

            {/* Right Side: Audit Findings, Pipeline Trace, Line Items, Rules, Citations & HITL */}
            <div className="findings-pane">
              <div className="card">
                <div className="card-header">
                  <div>
                    <span className="mono muted">{selectedClaim.claim_code} • {selectedClaim.policy_id}</span>
                    <h2>AI Recommendation: <DecisionBadge decision={review?.decision} /></h2>
                  </div>
                  <div className="header-actions">
                    <span className={`status-pill status-${selectedClaim.status}`}>{selectedClaim.status}</span>
                    <button className="btn-secondary" onClick={handleDownloadReport} title="Download JSON audit report">
                      <Download size={14} /> Report
                    </button>
                  </div>
                </div>

                {payout && (
                  <div className="payout-grid">
                    <div><span>Billed</span><strong className="mono">INR {payout.total_billed.toLocaleString()}</strong></div>
                    <div><span>Deducted</span><strong className="mono text-red">- INR {payout.total_deducted.toLocaleString()}</strong></div>
                    <div><span>Co-Pay</span><strong className="mono">- INR {payout.copay_amount.toLocaleString()}</strong></div>
                    <div><span>Approved Payout</span><strong className="mono text-green">INR {payout.approved_payout.toLocaleString()}</strong></div>
                  </div>
                )}

                {claimData && (
                  <div className="meta-grid">
                    <div><span>Patient:</span> {claimData.patient_name || 'Missing'}</div>
                    <div><span>Diagnosis:</span> {claimData.diagnosis || 'Missing'}</div>
                    <div><span>Admission:</span> {claimData.admission_date || 'Missing'}</div>
                    <div><span>Discharge:</span> {claimData.discharge_date || 'Missing'}</div>
                  </div>
                )}

                {claimData?.conflicts?.length > 0 && (
                  <div className="banner banner-error">
                    <AlertTriangle size={15} /> {claimData.conflicts.join(' | ')}
                  </div>
                )}

                {claimData?.slot_warnings?.length > 0 && (
                  <div className="banner banner-error">
                    <AlertTriangle size={15} /> {claimData.slot_warnings.join(' | ')}
                  </div>
                )}
              </div>

              {traceSteps.length > 0 && (
                <div className="card">
                  <h3>LangGraph Agent Execution Trace</h3>
                  <div className="trace-list">
                    {traceSteps.map((step, idx) => {
                      const [nodeName, ...rest] = step.split(':');
                      return (
                        <div key={idx} className="trace-step">
                          <span className="trace-num">{idx + 1}</span>
                          <div>
                            <strong className="mono">{nodeName}</strong>
                            <span className="muted"> — {rest.join(':')}</span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {claimData?.line_items?.length > 0 && (
                <div className="card">
                  <h3>Extracted Hospital Bill Line Items ({claimData.line_items.length})</h3>
                  <div className="table-scroll">
                    <table className="data-table compact-table">
                      <thead>
                        <tr>
                          <th>#</th>
                          <th>Description</th>
                          <th>Qty</th>
                          <th>Unit</th>
                          <th>Billed</th>
                          <th>Audit</th>
                        </tr>
                      </thead>
                      <tbody>
                        {claimData.line_items.map((item) => {
                          const cut = lineDeductionMap[item.line_id] || 0;
                          return (
                            <tr key={item.line_id} className={cut > 0 ? 'row-deducted' : ''}>
                              <td className="mono">{item.line_id}</td>
                              <td>{item.description}</td>
                              <td className="mono">{item.quantity ?? '—'}</td>
                              <td className="mono">{item.unit_price != null ? item.unit_price.toLocaleString() : '—'}</td>
                              <td className="mono">{item.billed_amount != null ? item.billed_amount.toLocaleString() : '—'}</td>
                              <td>
                                {cut > 0 ? (
                                  <span className="badge badge-red">-INR {cut.toLocaleString()}</span>
                                ) : (
                                  <span className="badge badge-green">Payable</span>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              <div className="card">
                <h3>Deterministic Python Rules</h3>
                <div className="rules-list">
                  {(selectedClaim.rule_results || []).map((r) => (
                    <div key={r.name} className={`rule-row ${r.passed ? 'rule-pass' : 'rule-fail'}`}>
                      {r.passed ? <CheckCircle2 size={16} /> : <XCircle size={16} />}
                      <div>
                        <strong className="mono">{r.name}</strong>
                        <p>{r.detail}</p>
                      </div>
                    </div>
                  ))}
                </div>

                {payout?.deductions?.length > 0 && (
                  <div className="deductions-box">
                    <h4>Itemized Deductions</h4>
                    <ul>
                      {payout.deductions.map((d, i) => (
                        <li key={i}>
                          <strong>{d.description}</strong> — <span className="mono text-red">-INR {d.deducted_amount}</span> ({d.reason})
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>

              <div className="card">
                <h3>Cited Policy Reasons (Click a Clause to Inspect)</h3>
                {(review?.reasons || []).map((reason, idx) => (
                  <div key={idx} className="citation-item">
                    <p>{reason.statement}</p>
                    <blockquote>&ldquo;{reason.quote}&rdquo;</blockquote>
                    <button
                      className="btn-link"
                      onClick={() =>
                        setActiveClause(
                          clauseMap[reason.clause_id] || {
                            clause_id: reason.clause_id,
                            section_title: 'Policy Clause',
                            page_number: 1,
                            full_text: reason.quote,
                          }
                        )
                      }
                    >
                      Inspect Clause {reason.clause_id}
                    </button>
                  </div>
                ))}

                {activeClause && (
                  <div className="clause-drawer">
                    <div className="card-header">
                      <strong>Clause {activeClause.clause_id} — {activeClause.section_title} (Page {activeClause.page_number})</strong>
                      <button className="btn-secondary" onClick={() => setActiveClause(null)}>Close</button>
                    </div>
                    <p>{activeClause.full_text}</p>
                  </div>
                )}
              </div>

              <div className="card">
                <h3>Human-in-the-Loop Reviewer Decision</h3>

                {isFinalized && latestHumanLog && !editFinalized ? (
                  <div className={`finalized-banner ${selectedClaim.status === 'overridden' ? 'finalized-amber' : 'finalized-green'}`}>
                    <div>
                      <strong>
                        {selectedClaim.status === 'overridden' ? 'Overridden' : 'Approved'} by{' '}
                        <span className="mono">{latestHumanLog.actor_role}</span> →{' '}
                        <DecisionBadge decision={latestHumanLog.final_decision} />
                      </strong>
                      <p className="muted" style={{ margin: '0.35rem 0 0' }}>{latestHumanLog.reason}</p>
                    </div>
                    <button className="btn-secondary" onClick={() => setEditFinalized(true)}>
                      Change Decision
                    </button>
                  </div>
                ) : (
                  <>
                    <div className="hitl-actions">
                      <button className="btn-primary" disabled={loading} onClick={() => handleDecision('approve')}>
                        Approve AI Decision
                      </button>
                      <button className="btn-secondary" onClick={() => setOverrideOpen(!overrideOpen)}>
                        Override Decision
                      </button>
                    </div>

                    {overrideOpen && (
                      <div className="override-form">
                        <select value={overrideDecision} onChange={(e) => setOverrideDecision(e.target.value)}>
                          <option value="approve">Approve</option>
                          <option value="partial_approve">Partial Approve</option>
                          <option value="reject">Reject</option>
                          <option value="needs_info">Needs Info</option>
                        </select>
                        <textarea
                          rows={2}
                          placeholder="Mandatory reason for override (stored in audit log)..."
                          value={overrideReason}
                          onChange={(e) => setOverrideReason(e.target.value)}
                        />
                        <button className="btn-primary" disabled={loading} onClick={() => handleDecision('override')}>
                          Save Override
                        </button>
                      </div>
                    )}
                  </>
                )}

                {selectedClaim.audit_logs?.length > 0 && (
                  <div className="audit-box">
                    <h4>Audit Trail</h4>
                    {selectedClaim.audit_logs.map((log, i) => (
                      <div key={i} className="audit-row">
                        <span className="mono">{log.actor_role}</span> • <strong>{log.action}</strong> → {log.final_decision} ({log.reason})
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
