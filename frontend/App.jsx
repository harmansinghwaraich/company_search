import React, { useEffect, useRef, useState } from "react";

const DEFAULT_USERNAME = "harman";
const DEFAULT_EMAIL = "harman@gmail.com";

function buildLocationFromParts({ city, state, country, locality }) {
  const parts = [];
  if (city) parts.push(city.trim());
  if (state) parts.push(state.trim());
  if (country) parts.push(country.trim());
  if (parts.length === 0 && locality) {
    const lparts = locality.split(",").map((p) => p.trim());
    return [...new Set(lparts)].join(", ");
  }
  return [...new Set(parts)].join(", ");
}

function optionToValueLabel(opt) {
  if (typeof opt === "string") return { value: opt, label: opt };
  if (!opt) return { value: "", label: "" };
  const value = String(opt.key ?? opt.value ?? opt.id ?? opt.name ?? JSON.stringify(opt));
  let label = opt.label ?? opt.name ?? opt.key ?? opt.value ?? "";
  if (!label) {
    try {
      label = JSON.stringify(opt);
    } catch (e) {
      label = String(opt);
    }
  }
  return { value, label };
}

function tagToName(t) {
  if (!t) return "";
  if (typeof t === "string") return t;
  return t.tag_name ?? t.name ?? t.label ?? "";
}

export default function App() {
  const defaultApiBase =
    window.location.hostname === "localhost"
      ? "http://localhost:8080"
      : "http://api:8080";

  const [username, setUsername] = useState(DEFAULT_USERNAME);
  const [email, setEmail] = useState(DEFAULT_EMAIL);
  const [apiBase, setApiBase] = useState(defaultApiBase);

  const [searchType, setSearchType] = useState("synonym");
  const [query, setQuery] = useState("");

  const [filterValues, setFilterValues] = useState({});
  const [draftFilters, setDraftFilters] = useState({});
  const [userTags, setUserTags] = useState([]);
  const [selectedTag, setSelectedTag] = useState("");

  const [results, setResults] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [sortBy, setSortBy] = useState("relevance");
  const [sortOrder, setSortOrder] = useState("desc");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // Tag modal state
  const [tagModalOpen, setTagModalOpen] = useState(false);
  const [tagModalCompany, setTagModalCompany] = useState(null);
  const [tagModalSelectedTag, setTagModalSelectedTag] = useState("");
  const [createTagMode, setCreateTagMode] = useState(false);
  const [newTagName, setNewTagName] = useState("");

  // NEW: version to re-trigger initial loaders after tag add/remove
  const [tagVersion, setTagVersion] = useState(0);

  const abortRef = useRef(null);

  const urlFor = (path, params = {}) => {
    const u = new URL(path, apiBase || window.location.origin);
    Object.entries(params).forEach(([k, v]) => {
      if (v === undefined || v === null || v === "") return;
      u.searchParams.set(k, String(v));
    });
    return u.toString();
  };

  // Fetch helpers
  async function safeFetchJson(url, opts = {}) {
    try {
      // NEW: force fresh responses (no cache)
      const res = await fetch(url, { cache: "no-store", ...opts });
      if (!res.ok) {
        console.warn("Fetch not ok", url, res.status);
        const text = await res.text().catch(() => "");
        return { __bad: true, status: res.status, text };
      }
      return await res.json();
    } catch (err) {
      console.error("Fetch error", url, err);
      return null;
    }
  }

  async function refreshFilterValues() {
    try {
      const fvUrl = urlFor("/api/v1/search/get_filter_values", { search_type: searchType });
      const fvData = await safeFetchJson(fvUrl);
      let norm = {};
      if (fvData && fvData.filters && typeof fvData.filters === "object") {
        Object.entries(fvData.filters).forEach(([k, arr]) => {
          if (!Array.isArray(arr)) {
            if (arr && typeof arr === "object") arr = Object.keys(arr);
            else arr = [];
          }
          norm[k] = arr;
        });
      } else {
        norm = {};
      }
      setFilterValues(norm);
      const initialDraft = {};
      Object.keys(norm).forEach((k) => {
        initialDraft[k] = draftFilters[k] ?? "";
      });
      // ensure founding year split keys exist
      initialDraft["founding_year_from"] = draftFilters["founding_year_from"] ?? "";
      initialDraft["founding_year_to"] = draftFilters["founding_year_to"] ?? "";
      setDraftFilters(initialDraft);
    } catch (err) {
      console.error("refreshFilterValues error", err);
    }
  }

  // returns array of tag names (normalized) and ensures selectedTag cleared if missing
  async function refreshTags() {
    try {
      const tagsUrl = urlFor("/api/v1/search/get_user_tags", { search_type: searchType, username });
      const data = await safeFetchJson(tagsUrl);
      const rawTags = Array.isArray(data) ? data : data?.tags ?? [];
      const names = rawTags.map(tagToName).filter(Boolean);
      setUserTags(names);
      // if currently selected tag is no longer present, clear it
      if (selectedTag && !names.includes(selectedTag)) {
        setSelectedTag("");
        // also clear results overlay since tag no longer exists
        setResults([]);
        setTotal(0);
      }
      return names;
    } catch (err) {
      console.error("refreshTags error", err);
      return [];
    }
  }

  // NEW: shared refresher used by useEffect AND tag handlers
  async function refreshInitialData() {
    await refreshFilterValues();
    await refreshTags();
  }

  // Initial load + re-run on tagVersion bump
  useEffect(() => {
    let mounted = true;
    (async () => {
      if (!mounted) return;
      await refreshInitialData();
    })();
    return () => {
      mounted = false;
      // best effort: cancel in-flight search on unmount
      if (abortRef.current) {
        try {
          abortRef.current.abort();
        } catch {}
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchType, apiBase, username, tagVersion]);

  // Main search function
  async function runSearch() {
    if (abortRef.current) {
      try {
        abortRef.current.abort();
      } catch {}
    }
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setLoading(true);
    setError(null);

    try {
      if (selectedTag) {
        const tagUrl = urlFor("/api/v1/search/get_tagged_companies", {
          search_type: searchType,
          username,
          tag_name: selectedTag,
          page,
          size,
        });
        const res = await fetch(tagUrl, { signal: ctrl.signal, cache: "no-store" }); // NEW: no-store
        if (!res.ok) throw new Error(`Tagged search ${res.status}`);
        const data = await res.json();
        const itemsRaw = data.tags ?? data.results ?? data.companies ?? [];
        const items = itemsRaw.map((t, i) => {
          const src = t.company_info ?? t.source ?? t._source ?? t;
          return {
            id: t.company_id ?? t.id ?? src.id ?? `${src.name}-${i}`,
            name: src.name,
            domain: src.domain ?? src.website ?? null,
            industry: src.industry,
            location: buildLocationFromParts({
              city: src.city,
              state: src.state,
              country: src.country,
              locality: src.locality,
            }),
            __raw: src,
          };
        });
        setResults(items);
        setTotal(items.length);
        setLoading(false);
        return;
      }

      const path =
        searchType === "synonym" ? "/api/v1/search/intelligent" : "/api/v1/search/semantic";
      const params = {
        q: query,
        username,
        email,
        page,
        size,
        sort_by: sortBy,
        sort_order: sortOrder,
      };
      Object.entries(draftFilters).forEach(([key, val]) => {
        if (val !== undefined && val !== null && val !== "") {
          if (key === "founding_year_from" || key === "founding_year_to") {
            params[key] = Number(val);
          } else {
            params[key] = String(val);
          }
        }
      });

      const url = urlFor(path, params);
      const res = await fetch(url, { signal: ctrl.signal, cache: "no-store" }); // NEW: no-store
      if (!res.ok) throw new Error(`Search failed ${res.status}`);
      const data = await res.json();
      const hits = data.hits ?? data.results ?? [];
      const items = hits.map((hit, i) => {
        const src = hit._source ?? hit.source ?? hit;
        return {
          id: hit.id ?? src.id ?? `${src.name}-${i}`,
          name: src.name,
          domain: src.domain ?? src.website ?? null,
          industry: src.industry,
          location: buildLocationFromParts({
            city: src.city,
            state: src.state,
            country: src.country,
            locality: src.locality,
          }),
          __raw: src,
        };
      });
      setResults(items);
      setTotal(data.total ?? items.length);
    } catch (err) {
      if (err.name !== "AbortError") {
        console.error(err);
        setError(err.message || "Search failed");
        setResults([]);
      }
    } finally {
      setLoading(false);
    }
  }

  // Tag / untag API calls with robust handling
  async function tagCompanyApi(tag_name, company_id) {
    const url = urlFor("/api/v1/search/tag_company");
    const body = { search_type: searchType, username, email, tag_name, company_id };
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store", // NEW
    });
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(`Tag API failed ${res.status}: ${text}`);
    }
    return await res.json();
  }

  // Fixed untag API (declare res, include username/email/search_type; return json or text)
  async function untagCompanyApi(tag_name, company_id) {
    const url = urlFor("/api/v1/search/untag_company");
    const body = { search_type: searchType, username, email, tag_name, company_id };
    const res = await fetch(url, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store", // NEW
    });
    if (!res.ok) {
      const text = await res.text().catch(() => "");
      throw new Error(`Untag API failed ${res.status}: ${text}`);
    }
    try {
      return await res.json();
    } catch {
      return await res.text();
    }
    // (unreachable) do not call refreshTags() here
  }

  // UI handlers for tag modal
  function openTagModal(company) {
    setTagModalCompany(company);
    setTagModalSelectedTag("");
    setCreateTagMode(false);
    setNewTagName("");
    setTagModalOpen(true);
  }

  async function handleAddTag() {
    const company = tagModalCompany;
    const tagName = createTagMode ? newTagName.trim() : tagModalSelectedTag;
    if (!tagName) {
      alert("Please provide a tag name");
      return;
    }
    try {
      setLoading(true);
      await tagCompanyApi(tagName, company.id);
      setTagModalOpen(false);

      // Immediate refresh (same as initial load)
      await refreshInitialData();

      // if user is viewing a tag, re-run the tagged search so UI shows the newly tagged company
      if (selectedTag && selectedTag === tagName) {
        await runSearch();
      }

      // NEW: bump version so useEffect reruns loaders
      setTagVersion((v) => v + 1);

      // NEW: small delayed re-fetch to avoid any backend eventual consistency
      setTimeout(async () => {
        await refreshInitialData();
        if (selectedTag && selectedTag === tagName) {
          await runSearch();
        }
      }, 600);
    } catch (err) {
      alert("Failed to tag company: " + (err.message || err));
    } finally {
      setLoading(false);
    }
  }

  async function handleRemoveTagFromCompany(company) {
    if (!selectedTag) {
      alert("No tag selected");
      return;
    }
    const currentTag = selectedTag;
    try {
      setLoading(true);
      await untagCompanyApi(currentTag, company.id);

      // refresh tags & filters first (this will clear selectedTag if it's removed)
      const updatedTags = await refreshTags();
      await refreshFilterValues();

      // If the tag still exists (maybe there are other companies with same tag), re-run the tagged search
      if (updatedTags.includes(currentTag)) {
        // ensure selectedTag is still set (refreshTags may have cleared it if missing)
        setSelectedTag(currentTag);
        await runSearch();
      } else {
        // tag no longer exists -> clear overlay and results
        setSelectedTag("");
        setResults([]);
        setTotal(0);
      }

      // NEW: bump version so useEffect reruns loaders
      setTagVersion((v) => v + 1);

      // NEW: small delayed re-fetch to avoid stale reads
      setTimeout(async () => {
        const againTags = await refreshTags();
        await refreshFilterValues();
        if (againTags.includes(currentTag)) {
          setSelectedTag(currentTag);
          await runSearch();
        }
      }, 600);
    } catch (err) {
      alert("Failed to remove tag: " + (err.message || err));
    } finally {
      setLoading(false);
    }
  }

  function applyFilters() {
    // validate founding years before applying
    const from = draftFilters?.founding_year_from;
    const to = draftFilters?.founding_year_to;
    if (from && to && Number(from) > Number(to)) {
      alert('Founding year "From" must be less than or equal to "To". Please correct the values.');
      return;
    }
    setPage(1);
    runSearch();
  }

  function clearFilters() {
    setDraftFilters({});
    setSelectedTag("");
    setResults([]);
    setTotal(0);
  }

  // helper to detect invalid founding year pair
  const foundingYearsInvalid = !!(
    draftFilters?.founding_year_from &&
    draftFilters?.founding_year_to &&
    Number(draftFilters.founding_year_from) > Number(draftFilters.founding_year_to)
  );

  const overlayActive = !!selectedTag;
  const totalPages = Math.max(1, Math.ceil(total / size));

  return (
    <div style={{ display: "flex", minHeight: "100vh", background: "#fafafa", fontFamily: "Inter, sans-serif" }}>
      {/* Sidebar */}
      <aside style={{ width: 340, background: "#fff", borderRight: "1px solid #ddd", padding: 16, position: "relative" }}>
        {/* controls area */}
        <div style={{ position: "relative" }}>
          {overlayActive && (
            <div style={{ position: "absolute", inset: 0, background: "rgba(180,180,180,0.6)", backdropFilter: "blur(3px)", zIndex: 10 }} />
          )}

          <div style={{ pointerEvents: overlayActive ? "none" : "auto", opacity: overlayActive ? 0.6 : 1 }}>
            <h2 style={{ marginTop: 0 }}>Filters</h2>

            <div style={{ marginBottom: 12 }}>
              <label>Username</label>
              <input value={username} onChange={(e) => setUsername(e.target.value)} style={{ width: "100%" }} disabled={overlayActive} />
            </div>

            <div style={{ marginBottom: 12 }}>
              <label>Email</label>
              <input value={email} onChange={(e) => setEmail(e.target.value)} style={{ width: "100%" }} disabled={overlayActive} />
            </div>

            <div style={{ marginBottom: 12 }}>
              <label>API Base</label>
              <input value={apiBase} onChange={(e) => setApiBase(e.target.value)} style={{ width: "100%" }} disabled={overlayActive} />
            </div>

            <div>
              <label>Search Type</label>
              <select value={searchType} onChange={(e) => setSearchType(e.target.value)} style={{ width: "100%", marginTop: 4 }} disabled={overlayActive}>
                <option value="synonym">Synonym (intelligent)</option>
                <option value="vector">Vector (semantic)</option>
              </select>
            </div>

            <div style={{ marginTop: 12 }}>
              <label>Query</label>
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. tech companies in california" style={{ width: "100%", marginTop: 4 }} disabled={overlayActive} />
            </div>

            {/* Filters rendering */}
            {Object.keys(filterValues).map((key) => {
              // Special-case founding_years -> render two selects
              if (key === "founding_years") {
                const currentYear = new Date().getFullYear();
                const yearsList = (filterValues[key] || [])
                  .map((y) => (typeof y === "object" && y !== null ? y.key : y))
                  .filter(
                    (yr) =>
                      yr !== undefined &&
                      yr !== null &&
                      !Number.isNaN(Number(yr)) &&
                      Number(yr) <= currentYear
                  )
                  .map(String);

                return (
                  <div style={{ marginTop: 12 }} key={key}>
                    <label style={{ textTransform: "capitalize" }}>Founding years</label>
                    <div style={{ display: "flex", gap: 8, marginTop: 6 }}>
                      <select
                        key={`from-${yearsList.join("|")}-${draftFilters["founding_year_from"] ?? ""}`}
                        style={{ flex: 1 }}
                        value={draftFilters["founding_year_from"] || ""}
                        onChange={(e) => {
                          const v = e.target.value;
                          setDraftFilters((p) => {
                            const next = { ...p, founding_year_from: v };
                            if (next.founding_year_to && Number(v) > Number(next.founding_year_to)) {
                              next.founding_year_to = v;
                            }
                            return next;
                          });
                        }}
                        disabled={overlayActive}
                      >
                        <option value="">- from -</option>
                        {yearsList.map((y, i) => (
                          <option key={`from-${y}-${i}`} value={y}>
                            {y}
                          </option>
                        ))}
                      </select>

                      <select
                        key={`to-${yearsList.join("|")}-${draftFilters["founding_year_to"] ?? ""}`}
                        style={{ flex: 1 }}
                        value={draftFilters["founding_year_to"] || ""}
                        onChange={(e) => {
                          const v = e.target.value;
                          setDraftFilters((p) => {
                            const next = { ...p, founding_year_to: v };
                            if (next.founding_year_from && Number(next.founding_year_from) > Number(v)) {
                              next.founding_year_from = v;
                            }
                            return next;
                          });
                        }}
                        disabled={overlayActive}
                      >
                        <option value="">- to -</option>
                        {yearsList.map((y, i) => (
                          <option key={`to-${y}-${i}`} value={y}>
                            {y}
                          </option>
                        ))}
                      </select>
                    </div>
                    {foundingYearsInvalid && <div style={{ color: "crimson", marginTop: 6 }}>From must be ≤ To</div>}
                  </div>
                );
              }

              // default rendering for other filters
              return (
                <div style={{ marginTop: 12 }} key={key}>
                  <label style={{ textTransform: "capitalize" }}>{key.replaceAll("_", " ")}</label>
                  <select
                    key={`${key}-${JSON.stringify(filterValues[key] ?? [])}-${draftFilters[key] ?? ""}`}
                    style={{ width: "100%", marginTop: 4 }}
                    value={draftFilters[key] || ""}
                    onChange={(e) => setDraftFilters((p) => ({ ...p, [key]: e.target.value }))}
                    disabled={overlayActive}
                  >
                    <option value="">- any -</option>
                    {(filterValues[key] || []).map((rawOpt, i) => {
                      const { value, label } = optionToValueLabel(rawOpt);
                      return (
                        <option key={`${key}-${value}-${i}`} value={value}>
                          {label}
                        </option>
                      );
                    })}
                  </select>
                </div>
              );
            })}
          </div>
        </div>

        {/* tag selector + buttons (always interactive) */}
        <div style={{ marginTop: 12 }}>
          <label>Custom Tag</label>
          {/* key based on userTags ensures the browser re-renders options when userTags changes */}
          <select
            key={`tag-select-${userTags.join("|")}`}
            style={{ width: "100%", marginTop: 4 }}
            value={selectedTag}
            onChange={(e) => {
              setSelectedTag(e.target.value);
              setPage(1);
            }}
          >
            <option value="">- none -</option>
            {userTags.map((t, i) => (
              <option key={i} value={t}>
                {t}
              </option>
            ))}
          </select>
        </div>

        <div style={{ marginTop: 16, display: "flex", gap: 8 }}>
          <button onClick={applyFilters} disabled={foundingYearsInvalid}>
            Apply
          </button>
          <button onClick={clearFilters}>Clear</button>
          {overlayActive && (
            <button
              onClick={() => {
                setSelectedTag("");
                setResults([]);
                setTotal(0);
              }}
            >
              Back
            </button>
          )}
        </div>
      </aside>

      {/* Main content */}
      <main style={{ flex: 1, padding: 24 }}>
        {selectedTag && (
          <div
            style={{
              background: "#eef2ff",
              border: "1px solid #c7d2fe",
              padding: 8,
              borderRadius: 6,
              marginBottom: 12,
            }}
          >
            📌 Showing results for tag:{" "}
            <strong style={{ textTransform: "capitalize" }}>{selectedTag}</strong>
          </div>
        )}

        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <h2 style={{ margin: 0 }}>Results</h2>
          <div>
            <label>Sort by:</label>{" "}
            <select value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
              <option value="relevance">Relevance</option>
              <option value="name">Name</option>
            </select>{" "}
            <select value={sortOrder} onChange={(e) => setSortOrder(e.target.value)}>
              <option value="desc">Desc</option>
              <option value="asc">Asc</option>
            </select>
          </div>
        </div>

        {loading && <p>Loading...</p>}
        {error && <p style={{ color: "red" }}>{error}</p>}

        {!loading && !error && results.length === 0 && <p>No results yet. Try searching.</p>}

        <ul style={{ listStyle: "none", padding: 0, marginTop: 12 }}>
          {results.map((r) => (
            <li
              key={r.id}
              style={{
                background: "#fff",
                padding: 12,
                marginBottom: 8,
                borderRadius: 6,
                border: "1px solid #eee",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <div>
                  <strong>{r.name}</strong>
                  <div>{r.industry}</div>
                  <div style={{ color: "#555" }}>{r.location}</div>
                </div>
                <div>
                  {!selectedTag && (
                    <button onClick={() => openTagModal(r)} style={{ marginLeft: 8 }}>
                      Tag
                    </button>
                  )}
                  {selectedTag && (
                    <button onClick={() => handleRemoveTagFromCompany(r)} style={{ marginLeft: 8 }}>
                      Remove tag
                    </button>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ul>

        {total > 0 && (
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <button
              disabled={page <= 1}
              onClick={() => {
                setPage((p) => Math.max(1, p - 1));
                runSearch();
              }}
            >
              Prev
            </button>
            <span>
              Page {page} / {Math.max(1, Math.ceil(total / size))}
            </span>
            <button
              disabled={page >= Math.max(1, Math.ceil(total / size))}
              onClick={() => {
                setPage((p) => p + 1);
                runSearch();
              }}
            >
              Next
            </button>
          </div>
        )}

        {/* Tag modal */}
        {tagModalOpen && (
          <div
            style={{
              position: "fixed",
              inset: 0,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              zIndex: 1000,
            }}
          >
            <div
              style={{ position: "absolute", inset: 0, background: "rgba(0,0,0,0.4)" }}
              onClick={() => setTagModalOpen(false)}
            />
            <div style={{ background: "#fff", padding: 20, borderRadius: 8, width: 420, zIndex: 1010 }}>
              <h3 style={{ marginTop: 0 }}>Add tag to {tagModalCompany?.name}</h3>

              {!createTagMode ? (
                <div>
                  <label>Select tag</label>
                  <select
                    value={tagModalSelectedTag}
                    onChange={(e) => setTagModalSelectedTag(e.target.value)}
                    style={{ width: "100%", marginTop: 8 }}
                  >
                    <option value="">- choose tag -</option>
                    {userTags.map((t, i) => (
                      <option key={i} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>

                  <div style={{ marginTop: 8 }}>
                    <button onClick={handleAddTag} disabled={!tagModalSelectedTag}>
                      Add Tag
                    </button>
                    <button style={{ marginLeft: 8 }} onClick={() => setCreateTagMode(true)}>
                      Create new tag
                    </button>
                    <button style={{ marginLeft: 8 }} onClick={() => setTagModalOpen(false)}>
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <div>
                  <label>New tag name</label>
                  <input
                    value={newTagName}
                    onChange={(e) => setNewTagName(e.target.value)}
                    style={{ width: "100%", marginTop: 8 }}
                  />
                  <div style={{ marginTop: 8 }}>
                    <button onClick={handleAddTag} disabled={!newTagName.trim()}>
                      Create & Add
                    </button>
                    <button style={{ marginLeft: 8 }} onClick={() => setCreateTagMode(false)}>
                      Back
                    </button>
                    <button style={{ marginLeft: 8 }} onClick={() => setTagModalOpen(false)}>
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
