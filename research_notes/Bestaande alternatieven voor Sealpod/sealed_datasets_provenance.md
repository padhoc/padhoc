# Sealed datasets & provenance: prior art for Sealpod's sealing / verification layer

Scope: tools, formats and standards for immutable, content-addressed, signed datasets with provenance manifests; their use for AI-agent-produced data; human approval bound to an exact dataset version; HMAC membership indexes / crypto-shredding under GDPR. Research date: 2026-10-27. GitHub stars / last push / license were pulled from the GitHub API on 2026-10-27 (cited as the repo URL). "NOASSERTION" means GitHub could not classify the license file.

---

## 1. Data versioning / immutable dataset tools: who produces a manifest with per-file hashes, query provenance, and a fetchable, verifiable ID?

### Takeaway
Content-addressed IDs are standard (Quilt top-hash, lakeFS commit digest, Oxen Merkle root, DVC/DataLad/HF git-based hashes), but none of these tools combines (a) a signed manifest that a third party can verify offline, (b) the source query recorded as provenance, and (c) human approval bound to that hash. The closest functional analog to "agent queries Postgres → frozen snapshot" is DVC's `import-db` (SQL query → CSV/JSON file tracked by MD5, no signature). The closest manifest analog is Quilt (SHA-256 per entry plus a top-hash over all hashes, also unsigned).

### Cited Findings

**Quilt (quiltdata/quilt)**: Apache-2.0, 1,373 stars, last push 2026-10-23. Describes itself as a platform that "helps teams and AI find, trust, and reuse data through deeply versioned … data packages" — [GitHub](https://github.com/quiltdata/quilt)
- A package = handle (AUTHOR/DESCRIPTION) + "cryptographic top-hash (or hash of hashes) that uniquely identifies package contents" + backing manifest — [Quilt docs (mental model)](https://docs.quilt.bio/mentalmodel); [older docs](https://docs.quilt.bio/version-3.5.x/mentalmodel)
- Manifest entries are tuples `(LOGICAL_KEY, PHYSICAL_KEYS, HASH, METADATA)`; the hash is "usually SHA-256" — [Quilt docs v3.x](https://docs.quilt.bio/version-3.4.x/mentalmodel)
- "Package instances are immutable"; "Once created, package contents never change"; each change "creates a new version with a unique hash"; a specific version is fetched with `top_hash=` — [Quilt docs](https://docs.quilt.bio/mentalmodel)
- Physical keys can include S3 version IDs; "buckets are branches" — [Quilt 4.1 docs](https://docs.quilt.bio/version-4.1.x/mentalmodel)
- Package-level and per-entry metadata (JSON) are supported — [Quilt docs](https://docs.quilt.bio/mentalmodel)
- No signing or approval mechanism is described on the mental-model page — [Quilt docs](https://docs.quilt.bio/mentalmodel)

**lakeFS (treeverse/lakeFS)**: 5,571 stars, last push 2026-10-21, GitHub license NOASSERTION — [GitHub](https://github.com/treeverse/lakeFS)
- "A commit is identified by its commit ID, a digest of all contents of the commit"; tags are "an immutable reference (always points to the same commit)"; commit metadata holds committer, timestamp, message "as well as arbitrary key/value pairs" — [lakeFS docs: model](https://docs.lakefs.io/understand/model/)
- Internally a Merkle tree whose leaf ranges are content-addressed, stored as SSTables — [lakeFS internals](https://docs.lakefs.io/concepts/internals/)
- Metadata search can query object metadata at a specific commit ID or tag — [lakeFS metadata search](https://docs.lakefs.io/datamanagment/metadata-search/)
- No documentation of cryptographically signed commits or tags was found (search returned none) — [lakeFS docs search results](https://docs.lakefs.io/understand/model/)
- lakeFS announced on 18 Nov 2025 that it acquired the DVC open source project from Iterative.ai. DVC continues as an independent OSS tool — [lakeFS blog](https://lakefs.io/blog/lakefs-acquires-dvc/); [DVC FAQ](https://dvc.org/blog/dvc-joins-lakefs-your-questions-answered/)

**DVC (now treeverse/dvc; iterative/dvc redirects)**: Apache-2.0, 15,945 stars, last push 2026-10-26 — [GitHub](https://github.com/treeverse/dvc)
- `.dvc` files list `outs`/`deps` with `hash`, `md5`/`etag`/`checksum`, `size`, `nfiles`, and a `db` field for deps. The `hash` field is "only `md5` … currently supported". ETag is used for S3/HTTP/Azure. Signing and SHA-256 are not mentioned — [DVC docs: .dvc files](https://doc.dvc.org/user-guide/project-structure/dvc-files)
- **`dvc import-db`**: "Snapshot a table or a SQL query results from a database into CSV/JSON format", via SQLAlchemy (PostgreSQL, Snowflake, BigQuery, etc.). The `.dvc` file records a `deps.db` block (`file_format`, `connection`, `table`) and the output's md5, with `frozen: true`. `dvc update` re-runs it "if the data source has changed". The docs do not show whether `--sql` imports store the query text. Parquet is not supported — [DVC docs: import-db](https://doc.dvc.org/command-reference/import-db)

**Dolt (dolthub/dolt)**: Apache-2.0, 24,753 stars, last push 2026-10-27, "Git for Data" SQL database — [GitHub](https://github.com/dolthub/dolt)
- Signed commits via GPG (`dolt commit -S <key_id>`), announced Sept 2024. The post predates the shipped feature, so its exact release was not confirmed — [DoltHub blog](https://www.dolthub.com/blog/2024-09-16-signed-commits/)

**Oxen.ai (Oxen-AI/Oxen)**: Apache-2.0, 1,202 stars, last push 2026-10-27 — [GitHub](https://github.com/Oxen-AI/Oxen)
- Custom Merkle tree in which node hashes derive from their children: "Once you bubble up the hashes to the root, you'll have a unique hash that can identify the state of the data" — [Oxen blog: Merkle Tree 101](https://ghost.oxen.ai/merkle-tree-101/)
- Each commit's Merkle tree is stored in `.oxen`, with file contents in a separate version store — [Oxen docs](https://docs.oxen.ai/getting-started/command-line/local_development)

**DataLad (datalad/datalad)**: 669 stars, last push 2026-10-27, GitHub license "Other" — [GitHub](https://github.com/datalad/datalad)
- `datalad run` writes a "run record" into the commit that links outputs to the command that produced them. `datalad rerun <SHA>` re-executes it. This is the closest thing among these tools to recording a "query/command as provenance" — [DataLad handbook](https://handbook.datalad.org/en/latest/basics/101-113-summary.html); [provenance use case](https://handbook.datalad.org/en/0.15/usecases/provenance_tracking.html)

**Pachyderm (pachyderm/pachyderm)**: GitHub API reports Apache-2.0, but the README badge says "license-Pachyderm" (conflict). 6,313 stars. **Last push 2025-02-03; last release v2.12.2 on 2025-01-15. Effectively dormant** — [GitHub](https://github.com/pachyderm/pachyderm)
- Acquired by HPE (announced 12 Jan 2023) for "reproducible AI" — [HPE press release](https://www.hpe.com/us/en/newsroom/press-release/2023/01/hewlett-packard-enterprise-acquires-pachyderm-to-expand-ai-at-scale-capabilities-with-reproducible-ai.html)
- README positions it as "data versioning and data lineage tracking" — [GitHub](https://github.com/pachyderm/pachyderm)

**Hugging Face datasets / Hub**: datasets lib Apache-2.0, 22,090 stars — [GitHub](https://github.com/huggingface/datasets)
- `load_dataset(revision=...)` accepts a commit SHA or tag (default `main`). Source is a mirrored doc page, not HF's own — [xorbits mirror of HF docs](https://xorbits.readthedocs.io/en/latest/reference/datasets/generated/xorbits.datasets.from_huggingface.html)
- Hub supports GPG-signed commits marked "Verified" once the public key is uploaded to the HF account. HF's stated rationale includes "ML benchmarks backed by a cryptographically-secure source" — [HF docs: GPG](https://huggingface.co/docs/hub/security-gpg)

**Apache Iceberg (apache/iceberg)**: Apache-2.0, 9,375 stars, last push 2026-10-26 — [GitHub](https://github.com/apache/iceberg)
- `snapshot-id` is "A unique long ID" (an identifier, not a content hash). The only `checksum` field in the table spec is a sub-field of the new `file` value type, not of data files — [Iceberg format spec](https://github.com/apache/iceberg/blob/main/format/spec.md)
- Branches and tags are named snapshot references with their own retention policies. The docs recommend tags for keeping historical snapshots for auditing and mention GDPR use — [Iceberg branching docs](https://iceberg.apache.org/docs/1.6.1/branching/)
- Branches support write-audit-publish (WAP) patterns — [Tabular blog](https://tabular.io/?p=550)

**Delta Lake (delta-io/delta)**: Apache-2.0, 9,058 stars — [GitHub](https://github.com/delta-io/delta)
- Optional "Version Checksum" file `{version}.crc` per commit, holding counts, sizes and metadata (tableSizeBytes, numFiles, …), meant "to enable the detection of non-compliant modifications". It is a consistency check, not a cryptographic signature — [Delta PROTOCOL.md](https://github.com/delta-io/delta/blob/master/PROTOCOL.md)

**Project Nessie**: Apache-2.0, 1,524 stars, "Transactional Catalog for Data Lakes with Git-like semantics" — [GitHub](https://github.com/projectnessie/nessie)

**Bauplan** (commercial lakehouse; public SDK repo BauplanLabs/bauplan, Apache-2.0, 28 stars) — [GitHub](https://github.com/BauplanLabs/bauplan)
- Explicitly targets AI agents: "Git-for-data branching is what makes it safe to hand that control to an agent". Agents work on isolated branches, validate with expectations (WAP), and merge "when the checks pass". A hosted MCP server manages branches, commits and tags. The current page describes automated checks as the gate and does **not** describe human sign-off, hashing, signing or exportable manifests — [Bauplan docs: connect your agent](https://docs.bauplanlabs.com/tutorial/connect-your-agent)
- Conflict: a search-engine summary of the older `/agents/overview` page said publication goes through a merge "a person has approved". That page now redirects, and the current page does not say this — [old URL](https://docs.bauplanlabs.com/agents/overview)
- An academic paper ("GitLake: Git-for-data for the agentic lakehouse") frames the merge into main as the review boundary for agent work — [arXiv 2607.08319](https://arxiv.org/pdf/2607.08319)

**KitOps (kitops-ml/kitops)**: Apache-2.0, 1,436 stars, "An open source DevOps tool from the CNCF for packaging and versioning AI/ML models, datasets, code, and configuration into an OCI Artifact" — [GitHub](https://github.com/kitops-ml/kitops)
- Third-party summaries claim SHA-256 digest immutability and cosign signing via OCI registries. The official KitOps signing docs were not found — [dev.co](https://dev.co/devops/open-source/kitops)

### Inferences
- Content addressing is solved and commoditized. Sealpod should not claim novelty for "hash of files → snapshot ID". Its novelty lies in what goes into the signed manifest (query, purpose, key stats, expiry, parent) and in what happens around it (approval binding, membership index, TTL).
- DVC `import-db` shows that "snapshot a SQL query result into an immutable, hashed file" is established practice. It uses MD5, has no signature, offers CSV/JSON only, has no dedup/key statistics, no purpose/approval, and keeps no data-free index after deletion. It is an analog worth citing in a Dutch report, not a replacement.
- Quilt's model (logical key → physical key + SHA-256 + metadata, top-hash over all hashes) is almost exactly Sealpod's file-hash section. Sealpod could copy the "top hash = hash over sorted entry hashes" idea, or even emit a Quilt-compatible manifest, but Quilt is S3/AWS-centric and has no signing.
- The lakehouse tools (lakeFS, Iceberg, Delta, Nessie, Bauplan) version tables in place for internal consumers. They are not designed to hand an external consumer a self-contained, offline-verifiable sealed artifact, and none of them signs.
- Bauplan + GitLake show that "agent writes on a branch → gate → publish" is now an explicit market pattern for agent-produced data. The gate there is automated checks or a merge, not a cryptographic approval bound to a hash and a destination.

### Gaps
- Could not confirm whether DVC stores the SQL text for `import-db --sql` (docs only show the `--table` example).
- Did not find how Dolt computes commit hashes, or whether Doltgres (Postgres-compatible Dolt) supports signed commits.
- Quilt: no doc found on how `top_hash` is computed in v6/v7, or on any package-signing feature (a Quilt docs query endpoint exists but was not usable).
- No official KitOps documentation on signing was retrieved.
- lakeFS license: GitHub reports NOASSERTION. Apache-2.0 was not verified.

---

## 2. Provenance / metadata standards: OpenLineage, W3C PROV, Croissant (incl. RAI), Frictionless, D&TA / OASIS DPS, C2PA, schema.org

### Takeaway
These standards describe datasets, their lineage, and sometimes per-file checksums (Croissant `sha256`, Frictionless `hash`, schema.org `sha256`). None defines a signature over the description, and none defines approval or retention semantics. C2PA is the only one with a signed-manifest model and explicit (non-normative) guidance for datasets: the dataset hash goes into a Content Credential, files are listed as ingredients, and the manifest is stored as a sidecar. Croissant 1.1 (Jan 2026) plus PROV-O is the most natural vocabulary for Sealpod's descriptive fields.

### Cited Findings

**MLCommons Croissant (mlcommons/croissant)**: repo Apache-2.0, 916 stars, last push 2026-10-05, latest GitHub release v1.1.1 (2026-10-05) — [GitHub](https://github.com/mlcommons/croissant)
- Croissant Format Specification **v1.1, published 2026-01-29**, spec licensed CC BY-ND 4.0. ML-specific features are "experimental and subject to change" — [Croissant 1.1 spec](https://docs.mlcommons.org/croissant/docs/croissant-spec-1.1.html)
- FileObject `sha256` ("Checksum for the file contents"). For versioned datasets the spec "strongly recommends" checksums on all FileObjects. Live datasets (`isLiveDataset`) should not carry them — [Croissant 1.1 spec](https://docs.mlcommons.org/croissant/docs/croissant-spec-1.1.html)
- Provenance via W3C PROV-O (`prov:wasDerivedFrom`, `prov:wasGeneratedBy` → activity, `prov:wasAttributedTo` → agent) at dataset, file, RecordSet, field and even value level. Versioning via schema.org `version` (SemVer). Usage policies via ODRL (`sc:usageInfo`) — [Croissant 1.1 spec](https://docs.mlcommons.org/croissant/docs/croissant-spec-1.1.html)
- **No digital-signature mechanism** in the spec. AI agents are mentioned only as consumers (discovery, RAI evaluation), not as producers — [Croissant 1.1 spec](https://docs.mlcommons.org/croissant/docs/croissant-spec-1.1.html)
- ODI announcement: 1.1 adds "machine-actionable provenance … built on W3C PROV-O" and usage policies — [ODI](https://theodi.org/news-and-events/blog/croissant-11/)
- Croissant records in practice declare `conformsTo` croissant/1.1 and RAI/1.0 — [Croissant Baker, arXiv 2605.15079](https://arxiv.org/pdf/2605.15079)
- A World Bank cookbook advises, as general practice, signing the manifest so its checksums cover the files. This is not Croissant-native — [World Bank ai4data cookbook](https://worldbank.github.io/ai4data/cookbook/ml-ready-datasets/version)

**OpenLineage (OpenLineage/OpenLineage)**: Apache-2.0, 2,728 stars, last push 2026-10-27 — [GitHub](https://github.com/OpenLineage/OpenLineage)
- An event model of run / job / dataset facets. The example event shows a `sql` job facet, a `schema` dataset facet and a `parent` run facet. The facets overview page mentions no hash, checksum, signing or integrity facet — [OpenLineage facets](https://openlineage.io/docs/spec/facets/)

**Frictionless / Data Package (frictionlessdata/datapackage)**: Unlicense, 593 stars, last push 2026-08-25 — [GitHub](https://github.com/frictionlessdata/datapackage)
- Data Package v2.0 was released June 2024 and is maintained by the Open Knowledge Foundation — [Frictionless blog](https://frictionlessdata.io/blog/2024/06/26/datapackage-v2-release/)
- Resources carry a `hash` property. The library's `hashing` option selects the algorithm (e.g. sha256). Older string format: `"sha256:…"` — [Frictionless framework docs](https://v4.framework.frictionlessdata.io/docs/guides/framework/resource-guide); [GitHub issue via lightrun](https://lightrun.com/answers/frictionlessdata-specs-hash-should-be-an-object)

**Data & Trust Alliance Data Provenance Standards → OASIS DPS TC**
- D&TA (2023) proposed 8 standards: source, legal rights, privacy & protection, generation date, data type, generation method, intended use & restrictions, lineage — [BusinessWire](https://www.businesswire.com/news/home/20231130851266/en/Leading-Corporations-Introduce-Data-Provenance-Standards)
- The OASIS DPS TC was launched 8 Apr 2025 on the basis of D&TA DPS v1.0.0 and is co-chaired by Cisco and IBM — [OASIS call for participation](https://groups.oasis-open.org/discussion/call-for-participation-data-provenance-standard-dps-tc); [stratml listing](https://www.stratml.us/docs/DPSTC.xml)
- "Data Provenance Metadata Version 1.0" went to public review (announcement 13 May 2026) — [OASIS invitation to comment](https://groups.oasis-open.org/discussion/invitation-to-comment-on-dps-tcs-data-provenance-metadata-version-10-csd01)
- Version conflict: the announcement calls it CSD01, while the spec file in the TC repo says "Committee Specification Draft 02", dated 07 May 2026. Root object fields are `$schema`, `schema-version` ("1.0"), `id`, `revision-history`, `version`, etc. A keyword search of the spec markdown found no hash, checksum or signature fields. "Integrity" appears only in the intro prose — [oasis-tcs/dps prov-meta-1.0](https://github.com/oasis-tcs/dps/tree/main/prov-meta-1.0)

**W3C PROV**: Croissant 1.1 recommends the W3C PROV Ontology (PROV-O) as its provenance model — [Croissant 1.1 spec](https://docs.mlcommons.org/croissant/docs/croissant-spec-1.1.html); [W3C PROV overview](https://www.w3.org/TR/prov-overview/)

**C2PA / Content Credentials**
- Spec v2.3 is dated 2026-01-05 — [C2PA spec PDF 2.3](https://spec.c2pa.org/specifications/specifications/2.3/specs/_attachments/C2PA_Specification.pdf)
- A manifest consists of a claim, assertions, a signature and a hard-binding hash of the asset's bytes — [fast.io guide](https://www.fast.io/resources/c2pa-content-credentials-metadata-extraction-verification/)
- Manifests that cannot be embedded live in sidecar `.c2pa` files or at remote locations — [CAI docs](https://opensource.contentauthenticity.org/docs/manifest/understanding-manifest)
- C2PA AI/ML guidance (v1.4) explicitly covers datasets. "The dataset's hash, which is stored in the Content Credential, can be used to verify that it has not been modified by a data poisoning attack". Multi-file data can be "protected by a top-level Content Credential which includes each of the files as ingredients". Text and binary datasets use a sidecar manifest — [C2PA AI/ML guidance](https://c2pa.org/specifications/specifications/1.4/ai-ml/ai_ml.html)
- crJSON (JSON-LD view) is "a derived view, not a canonical source of truth" and cannot be used as input — [C2PA crJSON spec](https://spec.c2pa.org/specifications/specifications/2.4/crJSON/crjson-format.html)
- Rust SDK contentauth/c2pa-rs: 437 stars, active (last push 2026-10-27) — [GitHub](https://github.com/contentauth/c2pa-rs)
- **Intel Labs Atlas**: a framework for ML lifecycle provenance that combines C2PA and SLSA with transparency logs and TEEs — [arXiv 2502.19567](https://arxiv.org/html/2502.19567v2). `atlas-cli` creates and verifies "C2PA manifests for machine learning models, datasets, and related artifacts". Apache-2.0, 22 stars, last push 2026-10-19, and it carries a "currently in active development" warning — [GitHub](https://github.com/IntelLabs/atlas-cli); [docs.rs atlas-c2pa-lib](https://docs.rs/atlas-c2pa-lib). OpenSSF AI/ML WG work builds on Atlas, "which currently supports OMS-compliant C2PA metadata" — [ossf/ai-ml-security#40](https://github.com/ossf/ai-ml-security/issues/40)

**schema.org Dataset**: `sha256` is defined on MediaObject ("The SHA-2 SHA256 hash of the content of the item"). No signature property was found on that page — [schema.org/sha256](https://schema.org/sha256)

### Inferences
- Descriptive metadata: Sealpod's manifest fields (source, query, purpose, schema, row counts, parent) map cleanly onto Croissant 1.1 + PROV-O. The query becomes a `prov:Activity` via `prov:wasGeneratedBy`, `parent_id` maps to `prov:wasDerivedFrom`, the agent to `prov:wasAttributedTo`, and the Parquet files become FileObjects with `sha256`. Purpose and restrictions could use ODRL `usageInfo`. Emitting a Croissant view of a snapshot would make Sealpod interoperable with ML tooling without changing its signed core.
- None of these standards covers Sealpod's core: a signature over the manifest, approval bound to a fingerprint and destination, deletion of the data while proof is retained, or the membership index. Sealpod's spec therefore has room to be a thin "seal profile" layered on top of an existing vocabulary rather than a competing vocabulary.
- C2PA is conceptually closest (signed claim + hard binding + ingredients ≈ parent snapshots) and has dataset guidance. However, its trust model is X.509 certificate-based, its tooling is media-oriented (JUMBF), and the canonical format is binary. Adopting C2PA would add weight for small Postgres extracts. It is a reasonable "export format" option, but a poor core format.
- OASIS DPS (in public review 2026) is the most likely "official" data-provenance standard for enterprise buyers. A mapping of Sealpod fields to DPS metadata would strengthen the open-standard story.

### Gaps
- Did not retrieve OpenLineage's full dataset facet catalog (e.g. whether a dataset-version facet exists). Only the overview page was checked.
- Did not confirm the Frictionless v2 normative `hash` format, i.e. whether the `sha256:` prefix is required.
- Did not find whether C2PA 2.2/2.3 normatively defines a dataset or training-data assertion beyond the v1.4 AI/ML guidance.
- The D&TA v1.0.0 field-level schema and the final DPS ballot outcome were not retrieved.
- No evidence found of Croissant RAI defining signing. A "Policy Profile for Croissant" paper exists ([arXiv 2609.19640](https://arxiv.org/pdf/2609.19640)) but was not read.

---

## 3. Signing / attestation for data (Sigstore, OMS, in-toto/SLSA, OCI, Parquet encryption, datasig) and AI-agent output attestations (2025–2026)

### Takeaway
The mature signing stack (Sigstore bundle, DSSE, in-toto Statement with a list of `(name, sha256)` subjects) is directly reusable for Sealpod's fingerprint. The OpenSSF Model Signing (OMS) spec already signs a manifest of per-file SHA-256 digests and explicitly allows datasets in the bundle, but it carries no dataset semantics. in-toto has no dataset predicate, no AI predicate and no human-review predicate. Agent-output attestation is an emerging 2026 area of IETF individual drafts (Crovia Seal: Ed25519 + SHA-256 + RFC 8785 canonical JSON + chaining + offline verification) with no adopted standard and no human-approval concept.

### Cited Findings

**OpenSSF Model Signing (OMS) spec + sigstore/model-transparency**
- `model-signing` library v1.0 was released April 2025 (Python, built on sigstore-python). Google said it "envisions extending this approach to also include datasets" — [Sigstore blog](https://blog.sigstore.dev/model-transparency-v1.0); [Google Security blog](https://blog.google/security/taming-wild-west-of-ml-practical-mode/)
- OMS spec intro (25 Jun 2025): a detached signature format covering "multiple related artifacts — such as model weights, configs, tokenizers, and datasets" in one unit. The manifest lists every file by SHA-256. The format follows the Sigstore Bundle Format and is PKI-agnostic (private PKI, self-signed, bare keys, Sigstore keyless). Authors are from Google, HiddenLayer and NVIDIA — [OpenSSF blog](https://openssf.org/blog/2025/06/25/an-introduction-to-the-openssf-model-signing-oms-specification/)
- Spec repo ossf/model-signing-spec: Apache-2.0 + Community Specification License 1.0, 30 stars, last push 2026-09-18. Since OMS v1 the tools are implemented separately from the spec. Optional predicates can carry "training data sources" — [GitHub](https://github.com/ossf/model-signing-spec)
- model-transparency: Apache-2.0, 249 stars, latest release v1.1.1 (2025-10-10). The signature is a Sigstore bundle containing a DSSE envelope with an in-toto Statement whose subjects are (file path, digest) pairs, predicate type `https://model_signing/signature/v1.0`. Signing options are Sigstore keyless, private keys, certificates/PKI, PKCS#11 and RFC 3161 timestamps. Verification recomputes file hashes and compares them with the signed values — [GitHub](https://github.com/sigstore/model-transparency)
- Secondary claim (unverified): NVIDIA has signed all NGC models with OMS since March 2025 — [search summary of OpenSSF/HiddenLayer pages](https://hiddenlayer.com/insight/openssf-model-signing-for-safer-ai-supply-chains)

**in-toto / SLSA**
- in-toto predicates in `spec/predicates`: provenance (SLSA), link, release, runtime-trace, SCAI, SPDX, CycloneDX, test-result, VSA, vulns, SVR, reference. **There is no dataset, ML/AI or human-review predicate** — [in-toto/attestation predicates](https://github.com/in-toto/attestation/tree/main/spec/predicates). Repo: 389 stars, active (last push 2026-10-26) — [GitHub](https://github.com/in-toto/attestation)
- SLSA provenance models a builder producing artifacts from an invocation with input "materials". A draft "dependency provenance" predicate exists — [SLSA provenance](https://slsa.dev/provenance/v0.2); [SLSA dependency provenance draft](https://slsa.dev/spec/draft/dependency-provenance)

**OCI artifacts / Notary / ORAS / cosign**
- ORAS: "OCI registry client - managing content like artifacts", 2,484 stars — [GitHub](https://github.com/oras-project/oras). Notation: "A CLI tool to sign and verify artifacts", 502 stars — [GitHub](https://github.com/notaryproject/notation). Cosign: 6,393 stars — [GitHub](https://github.com/sigstore/cosign)
- KitOps packages datasets as OCI artifacts (see §1) — [GitHub](https://github.com/kitops-ml/kitops). CNCF ModelPack spec covers packaging LLMs as OCI artifacts (237 stars) — [GitHub](https://github.com/modelpack/model-spec)
- Docker's `sbx kit sign` (a different tool) attaches cosign-compatible signatures to a kit manifest as an OCI referrer. `sbx kit provenance` treats attestations as VERIFIED only if their subject matches the kit's digest — [Docker docs](https://docs.docker.com/reference/cli/sbx/kit/sign/); [provenance](https://docs.docker.com/reference/cli/sbx/kit/provenance/)

**Parquet modular encryption**
- Plaintext-footer mode leaves the footer readable but "signed" so readers can detect tampering. The footer key is used to sign. With AES-GCM (the default), tampering with data and metadata is detected; AES-GCM-CTR protects only metadata — [parquet-format Encryption.md](https://apache.googlesource.com/parquet-format/+/HEAD/Encryption.md); [IBM Spark docs](https://www.ibm.com/docs/SSQNUZ_4.7.x/wsj/spark/parquet-encryption.html); [Arrow docs](https://arrow.apache.org/docs/dev/python/parquet/parquet_encryption.html)

**Trail of Bits datasig**: AGPL-3.0, 16 stars, last push 2026-09-30. A "proof-of-concept for fingerprinting a dataset" that produces a dataset `UID` and a `KeyedShaMinHash` similarity fingerprint for AIBOMs. Benchmarking is "currently broken" — [GitHub](https://github.com/trailofbits/datasig)

**Verifiable query execution (adjacent)**: Space and Time open-sourced "Proof of SQL" (June 2024), a ZK prover showing a query ran correctly over untampered data — [Decrypt](https://decrypt.co/235003/space-and-time-releases-sub-second-zk-prover-under-open-software-license/); [SxT docs](https://docs.spaceandtime.io/docs/welcome-to-space-and-time)

**AI-agent output attestations (2025–2026)**
- **Crovia Seal** (draft-crovia-seal-01, May 2026; Informational, Independent Submission; author Tarik En Nakhai, Crovia Trust, Italy). It is a signed JSON "receipt, not a verdict" for AI generator output. Required fields are `seal_version`, `seal_id`, `issuer`, `subject` (SHA-256 of input and output, lengths, modality), `generator`, `timestamp`, `chain` (SHA-256 of the previous seal, append-only per issuer), and `signature`. Optional fields are `checks`, `anchor` (transparency log) and `witnesses`. The signature is Ed25519 over a domain prefix `"CROVIA-SEAL-v1"` plus canonical JSON (CSC-1, a strict RFC 8785 JCS profile that rejects floats). Core verification needs no network. Human approval and revocation are explicitly out of scope. The draft's expiry dates are internally inconsistent — [IETF draft mirror](https://mirror.apps.cam.ac.uk/pub/doc/internet-drafts/draft-crovia-seal-01.html)
- **draft-mw-spice-intent-chain-00** (March 2026): each agent signs input and output hashes in a chain. Known only from a search snippet; not read in full — [IETF draft mirror](https://ftp.kaist.ac.kr/ietf/draft-mw-spice-intent-chain-00.html)
- **draft-bondar-wca-00** (Warrant Certificate Authority, March 2026): tool-call attestation, warrant certificates, and "Warrant Attestation Levels" WAL-0..3 modeled on SLSA levels. It certifies data sources to counter "semantic laundering" in tool calls — [IETF draft](https://www.ietf.org/archive/id/draft-bondar-wca-00.html)
- **CSAE** (PyPI): signed, hash-chained attestations for context passed between agents — [PyPI](https://pypi.org/project/csae/)
- Vendor guide (Fast.io, Apr 2026) defines "agent output attestation" as a signed record binding output to model, prompt and tool chain, citing SLSA, in-toto, Sigstore and C2PA as templates — [fast.io](https://fast.io/resources/ai-agent-output-attestation/)

### Inferences
- Sealpod's "fingerprint = hash of manifest signed with Ed25519" can be expressed **without inventing a new envelope**. Model it as an in-toto Statement (subjects = Parquet files with sha256, plus the manifest itself) with a Sealpod predicate type (e.g. `https://sealpod.dev/snapshot/v1`), wrapped in DSSE and optionally in a Sigstore bundle. This makes snapshots verifiable with cosign / model-signing-style tooling, and Kyverno or Binary-Authorization-style policy engines can consume them. Per-workspace Ed25519 keys fit the "bare keys / self-signed" PKI mode that OMS explicitly allows.
- Specify canonicalization explicitly. The Crovia Seal's choice of RFC 8785 JCS plus "no floats" plus a domain-separation prefix is a good template, because hashing "the manifest" is otherwise ambiguous. DSSE's PAE gives domain separation for free.
- Parquet modular encryption's footer "signature" uses the symmetric footer key, so a consumer needs the key to verify. It is not offline public-key verification and does not replace Sealpod's manifest signature. It could complement Sealpod for confidentiality.
- No found project signs **query-result snapshots produced by AI agents** with human approval. The agent-attestation drafts cover outputs and tool calls generically, and OMS / model-transparency cover models. Sealpod's niche (agent → SQL → sealed dataset → human approval → destination) appears unoccupied. Expect naming overlap with "seal" receipts (Crovia).
- datasig's keyed MinHash fingerprint idea (similarity between datasets without raw data) is adjacent to Sealpod's HMAC membership index. Note its AGPL-3.0 license, same as Sealpod core, if reuse is considered.

### Gaps
- No primary source confirming that model-transparency v1.x can sign arbitrary dataset directories in practice. It signs "a directory tree", so presumably yes, but it was not tested or documented.
- The status of the SPICE intent-chain draft (IETF SPICE WG adoption?) was not verified.
- No in-toto ITE or proposal for a dataset predicate was found. The in-toto ITE list was not checked.
- KitOps' own signing workflow was not confirmed from official docs.

---

## 4. Approval bound to a content hash: systems where a human approves an exact artifact/dataset version and approval is invalidated on change

### Takeaway
The pattern "approval = signed statement about a digest, enforced at the point of use" is mature for container images (Google Binary Authorization, Kyverno/Sigstore policy-controller attestations) and is codified in regulation (21 CFR 11.70 signature/record linking). ML registries (SageMaker, Databricks/MLflow) bind approval to a registry version record rather than a content hash. GitHub's "dismiss stale approvals" is the clearest "approval invalidated on change" UX. No system was found that applies digest-bound human approval to a dataset version plus a destination.

### Cited Findings
- **Google Binary Authorization**: an attestation is created by signing the image's unique digest to certify that a check was done on that exact image. At deploy time an attestor verifies it, and the image deploys only if all required attestations verify — [Google Cloud docs](https://docs.cloud.google.com/binary-authorization/docs/attestations)
- **Kyverno verifyImages**: rules can verify attestations (in-toto statements) and apply `conditions` over predicate contents. The docs include a code-review example that checks repository, branch and reviewers — [Kyverno docs](https://kyverno.io/docs/writing-policies/verify-images/sigstore); [1.12 docs](https://release-1-12-0.kyverno.io/docs/writing-policies/verify-images/sigstore/). Kyverno has 8,284 stars — [GitHub](https://github.com/kyverno/kyverno). Sigstore policy-controller has 182 stars — [GitHub](https://github.com/sigstore/policy-controller)
- **AWS SageMaker Model Registry**: `ModelApprovalStatus` per model package version (PendingManualApproval / Approved / Rejected). The status is set via `update_model_package` and moving to Approved can trigger CI/CD deployment — [AWS docs](https://docs.aws.amazon.com/sagemaker/latest/dg/model-registry-approve.html)
- **Databricks Unity Catalog / MLflow 3 deployment jobs** (Beta): creating a new model version triggers a job, an approver approves or rejects, and evaluation metrics are shown on the version page. The job runs as the model owner, so anyone with CREATE MODEL VERSION can run code in it — [Databricks docs](https://docs.databricks.com/aws/en/mlflow/deployment-job)
- **GitHub protected branches**: "dismiss stale pull request approvals" records the diff at approval time. If the diff changes, the approval becomes stale and re-approval is required — [GitHub docs](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)
- **21 CFR 11.70** (FDA, regulated electronic records): signatures must be "linked to their respective electronic records" so they cannot be "excised, copied, or otherwise transferred to falsify an electronic record" — [LII 21 CFR 11.70](https://www.law.cornell.edu/cfr/text/21/11.70)
- **in-toto** has VSA, test-result and release predicates but no human-review/approval predicate — [in-toto predicates](https://github.com/in-toto/attestation/tree/main/spec/predicates)
- **Bauplan** gates agent-written data with automated checks before merge (WAP). Human sign-off is not described on the current page — [Bauplan docs](https://docs.bauplanlabs.com/tutorial/connect-your-agent)
- **Data contracts**: the Open Data Contract Standard (Bitol, Apache-2.0, 1,192 stars, active) — [GitHub](https://github.com/bitol-io/open-data-contract-standard). Approval semantics were not investigated.

### Inferences
- Sealpod's "approval bound to signed fingerprint + destination" is effectively **Binary Authorization for datasets**. The approval itself should be a separate signed attestation (subject = snapshot fingerprint, predicate = {destination, approver, purpose, expiry}), so that it can be verified offline and a destination or policy engine can enforce it. This mirrors SLSA VSA and Binary Authorization attestations. Writing it as an in-toto predicate would make it consumable by Kyverno-style engines.
- "Removal-only children inherit approval" has no direct prior art found. GitHub's stale-approval rule invalidates on any diff change. Sealpod's rule is a deliberate, narrower exception and should be specified formally (e.g. child membership ⊂ parent membership, same query/purpose/destination, provable via the manifest and the HMAC index).
- Model registries show the market accepts "approval on a version", but there the version is a database record, not a hash. Sealpod's binding to a content hash is stronger and more like 21 CFR 11.70's record linking, which is useful framing for regulated buyers.

### Gaps
- No clinical or regulated data-release workflow tool was found that binds approval to a dataset hash (e.g. eCTD checksums, CDISC). Not searched in depth.
- ODCS approval / sign-off fields were not checked.
- MLflow OSS (non-Databricks) approval features beyond aliases were not checked.

---

## 5. Pseudonymised membership indexes, crypto-shredding and GDPR guidance (EDPB 2025)

### Takeaway
The EDPB Guidelines 01/2025 explicitly endorse keyed one-way functions (MACs/HMACs) with high-entropy secret keys as pseudonymisation. They also state that pseudonymised data stays personal data, and that erasing the secrets makes it anonymous **only if** the anonymity conditions are met. Hashed suppression lists are established practice in email marketing (mostly unkeyed or salted SHA-256, which is weaker than Sealpod's HMAC). Crypto-shredding is a well-known practitioner pattern whose legal sufficiency is contested. The CJEU's EDPS v SRB ruling (Sept 2025) introduced a "relative" view of pseudonymised data. EDPB anonymisation guidance (02/2026) is in consultation until 30 Oct 2026, which directly affects the "HMAC index after key destruction" claim.

### Cited Findings
- **EDPB Guidelines 01/2025 on Pseudonymisation**: "Adopted on 16 January 2025 … version for public consultation". Consultation ran 17 Jan to 14 Mar 2025 with 9 submissions — [EDPB consultation page](https://www.edpb.europa.eu/our-work-tools/documents/public-consultations/2025/guidelines-012025-pseudonymisation_en); [EDPB news](https://www.edpb.europa.eu/news/edpb-adopts-pseudonymisation-guidelines-and-paves-the-way-to-improve-cooperation-with_en)
  - Para 22: pseudonymised data "is to be considered information on an identifiable natural person … therefore personal", also when another party holds the additional information. "Even if all additional information retained by the pseudonymising controller has been erased, the pseudonymised data becomes anonymous only if the conditions for anonymity are met." — [EDPB 01/2025 PDF](https://www.edpb.europa.eu/system/files/2025-01/edpb_guidelines_202501_pseudonymisation_en.pdf)
  - Para 88: the transformation must involve secret information so that someone who knows an identifier cannot compute the pseudonym. Secrets need "sufficient entropy". Footnote 23 gives the example that an unkeyed SHA-256 of names can be matched — [EDPB PDF](https://www.edpb.europa.eu/system/files/2025-01/edpb_guidelines_202501_pseudonymisation_en.pdf)
  - Para 89: suitable algorithms are "cryptographic one-way functions like Message Authentication Codes (MACs)", preferred over encryption. If hash functions are used as building blocks, "specialized hash functions designed for secure password authentication" are advisable (footnote 26: argon2) — [EDPB PDF](https://www.edpb.europa.eu/system/files/2025-01/edpb_guidelines_202501_pseudonymisation_en.pdf)
  - Para 90–91: the keys are the "pseudonymisation secrets". Controllers need a plan to replace weak algorithms, ideally re-pseudonymising old pseudonyms with a second keyed function "without having to reconstitute the original personal data" — [EDPB PDF](https://www.edpb.europa.eu/system/files/2025-01/edpb_guidelines_202501_pseudonymisation_en.pdf)
  - Para 93: lookup tables are themselves personal data and part of the secrets — [EDPB PDF](https://www.edpb.europa.eu/system/files/2025-01/edpb_guidelines_202501_pseudonymisation_en.pdf)
  - Para 107–108: suitable building blocks include "(keyed) pre-image resistant cryptographic one-way functions (like HMACs)". Secrets must be kept confidential and protected against unauthorised *use*, and may be split via secret sharing. Para 109ff mentions HSM storage — [EDPB PDF](https://www.edpb.europa.eu/system/files/2025-01/edpb_guidelines_202501_pseudonymisation_en.pdf)
  - Para 35–41: the "pseudonymisation domain" is the context in which pseudonymised data should not be attributable. Para 116–118: person pseudonyms need long-term secrets and carry high risk, while "relationship pseudonyms" keep secrets "only for the time the relationship with the data subject lasts", with keys chosen per relationship — [EDPB PDF](https://www.edpb.europa.eu/system/files/2025-01/edpb_guidelines_202501_pseudonymisation_en.pdf)
  - Whether a post-consultation final version exists could not be confirmed. Secondary commentary: [Stibbe](https://stibbe.com/publications-and-insights/key-takeaways-and-insights-from-the-edpb-pseudonymisation-guidelines); [ICTRecht](https://www.ictrecht.nl/en/blog/pseudonymisation-new-guidelines-explained)
- **EDPB draft Guidelines 02/2026 on Anonymisation**: adopted for consultation 7 July 2026, consultation open until 30 Oct 2026 — [DLA Piper Privacy Matters](https://privacymatters.dlapiper.com/2026/08/eu-edpb-publishes-draft-guidelines-on-anonymisation/)
- **CJEU C-413/23 P, EDPS v SRB (4 Sept 2025)**: sufficiently pseudonymised data may be personal data for the original controller but not for a recipient who cannot re-identify. The judgment set aside the General Court ruling and referred the case back — [EUR-Lex](https://eur-lex.europa.eu/eli/C/2025/5551/oj/eng); [Bird & Bird](https://cm.twobirds.com/en/insights/2025/eu-the-srb-decision-a-new-era-for-personal-data-and-data-processing-agreements); [Jones Day](https://www.jonesday.com/de/insights/2025/09/cjeu-clarifies-scope-of-personal-data-in-edps-v-srb-decision)
- **Hashed suppression lists (email)**: the Certified Senders Alliance paper describes storing hashes instead of addresses, warns that unsalted hashes are open to rainbow tables, and suggests a salt plus a documented recipe — [CSA PDF](https://certified-senders.org/wp-content/uploads/2018/12/Suppression-Lists-GDPR-compliant.pdf). Customer.io hashes suppressed IDs and emails with SHA-256 in GDPR exports — [Customer.io docs](https://docs.customer.io/journeys/channels/email/deliverability/workspace-suppressions/). A Convex component keeps "opaque hash" tombstones that outlive erasure (vendor claim) — [Convex](https://www.convex.dev/components/vllnt/convex-suppression). The tension between Art. 17 erasure and suppression is discussed at [Suped](https://www.suped.com/email-deliverability/answers/should-i-delete-competitor-emails-from-my-suppression-list-if-they-request-it-under-gdpr)
- **Crypto-shredding**: per-subject or per-stream keys, where deleting the key makes the data unreadable — [Akka GDPR docs](https://doc.akka.io/docs/akka-enhancements/1.1/gdpr/index.html); [cqrs.com](https://www.cqrs.com/deeper-insights/gdpr-and-data-privacy/). Mathias Verraes' blog questions whether key deletion alone satisfies erasure and prefers separate removable stores for personal data — [verraes.net](https://verraes.net/2019/05/eventsourcing-patterns-throw-away-the-key/). Copies in projections, snapshots and backups are not covered by key deletion — [Akka](https://doc.akka.io/docs/akka-enhancements/1.1/gdpr/index.html)

### Inferences
- Sealpod's membership index (HMAC-SHA256 over normalized key, per-workspace secret) matches the EDPB's preferred construction (MAC with a high-entropy secret, paras 89/107). The para-89 advice to use password hashing (argon2) applies when *hash functions* are the building block. With a random 256-bit HMAC key, brute force without the key is infeasible, so HMAC is defensible. The spec should still state key entropy, storage (HSM/KMS), separation, and an algorithm-rotation plan (para 91: re-key by applying a second keyed function to the old pseudonyms).
- While the key exists, the index is **personal data** for the workspace (para 22). Sealpod must not market it as anonymous. Its legal basis is accountability or legitimate interest, with a defined retention period (the ~2 years in the design).
- After crypto-shredding the key, the EDPB position is "anonymous only if anonymity conditions are met". Whether that holds will depend on the pending Guidelines 02/2026 (consultation closes 30 Oct 2026) and, for recipients, on the SRB relative approach. Sealpod docs should frame key destruction as "renders the index practically unlinkable" rather than "anonymises".
- A per-workspace key gives a "relationship pseudonym"-like scope (paras 117–118). A per-workspace *and* per-retention-epoch key, as with EDPB footnote 32's daily secrets, would allow time-sliced shredding (e.g. destroy keys for snapshots older than 2 years) without losing newer proof. This is a design option worth noting.
- Industry practice (CSA paper, Customer.io) mostly uses unkeyed or salted SHA-256. Sealpod's keyed approach is stronger than common suppression-list practice and directly answers footnote 23's warning about matchable unkeyed hashes.

### Gaps
- Could not confirm whether a post-consultation final version of EDPB Guidelines 01/2025 has been adopted (as of Oct 2026), or whether paragraph numbers changed.
- No DPA guidance or ruling was found specifically on keyed-hash membership lists kept for accountability ("was this person in mailing X?") or on crypto-shredding as Art. 17 erasure.
- The text of draft EDPB Guidelines 02/2026 on anonymisation was not read. Only the DLA Piper summary was used.
- No academic or industry prior art was found that combines a *signed dataset manifest* with a *retained keyed-hash membership index after data deletion*. This combination appears novel, but absence of evidence is not proof.

---

## 6. Overall: could an existing open format or tool be reused, or would it make Sealpod redundant?

### Takeaway
No existing tool or standard makes Sealpod redundant. Each covers one slice: Quilt and lakeFS cover content-addressed versions, DVC import-db covers DB query snapshots, Croissant/PROV/DPS cover descriptive provenance, OMS/Sigstore/in-toto cover the signed list of file digests, Binary Authorization/Kyverno cover digest-bound approval, and EDPB-aligned HMAC covers pseudonymised membership. Nothing combines these for AI-agent-produced query results with human approval and retention-aware deletion. Several pieces can and should be **reused** rather than reinvented, chiefly the envelope/signature format and the descriptive vocabulary.

### Cited Findings
- OMS already signs a manifest of per-file SHA-256 digests in a Sigstore bundle / in-toto Statement and names datasets as eligible artifacts, but defines no dataset semantics — [OpenSSF blog](https://openssf.org/blog/2025/06/25/an-introduction-to-the-openssf-model-signing-oms-specification/); [model-transparency](https://github.com/sigstore/model-transparency)
- in-toto is designed for new predicate types under its "New Predicate Guidelines" — [in-toto attestation](https://github.com/in-toto/attestation/blob/v1.0.2/spec/predicates)
- Croissant 1.1 supports `sha256` per file and PROV-O lineage but has no signing — [Croissant 1.1](https://docs.mlcommons.org/croissant/docs/croissant-spec-1.1.html)
- C2PA guidance already describes datasets with file-level ingredients and sidecar manifests — [C2PA AI/ML guidance](https://c2pa.org/specifications/specifications/1.4/ai-ml/ai_ml.html)
- DVC import-db snapshots SQL query results into hashed files (MD5, CSV/JSON, unsigned) — [DVC docs](https://doc.dvc.org/command-reference/import-db)
- Binary Authorization binds deploy-time approval to an image digest — [Google Cloud](https://docs.cloud.google.com/binary-authorization/docs/attestations)
- Crovia Seal (IETF individual draft) shows the Ed25519 + SHA-256 + JCS + chaining design for AI-output receipts, without approval — [draft-crovia-seal-01](https://mirror.apps.cam.ac.uk/pub/doc/internet-drafts/draft-crovia-seal-01.html)

### Inferences
Reuse map (Sealpod component → best existing building block → what Sealpod still adds):

| Sealpod component | Reusable prior art | Sealpod-specific addition |
|---|---|---|
| SHA-256 per Parquet file + snapshot ID | Quilt top-hash pattern; OMS manifest; in-toto `subject[]` | Snapshot ID = hash over a canonical manifest that includes query/purpose/expiry/parent |
| Fingerprint signature (Ed25519, per workspace) | DSSE + in-toto Statement (+ optional Sigstore bundle); OMS "bare key" mode; RFC 8785 JCS canonicalization | Custom predicate type `…/sealpod/snapshot/v1`; offline verify CLI |
| Descriptive manifest (source, schema, query, purpose, parent) | Croissant 1.1 + PROV-O (`wasGeneratedBy` query activity, `wasDerivedFrom` parent); OASIS DPS mapping; ODRL for purpose | Query hash, key column + key type, invalid/duplicate counts, dedup rule, catalog version |
| Human approval bound to fingerprint + destination | Binary Authorization / SLSA VSA / Kyverno attestation model; 21 CFR 11.70 linking | Approval predicate with destination; "removal-only child inherits approval" rule |
| Parent/child snapshots | PROV `wasDerivedFrom`; C2PA ingredients; git-style parents (lakeFS/Dolt) | Formal subset proof for removal-only children |
| HMAC membership index retained after deletion | EDPB 01/2025 MAC guidance; hashed suppression lists | Per-workspace (optionally per-epoch) key, shreddable; survives Parquet TTL |
| TTL deletion of data, retain proof ~2 years | Iceberg tag retention (audit/GDPR); crypto-shredding pattern | Data-free verifiable record: manifest + signature + index outlive the Parquet |

- **Recommendation for the spec (Apache-2.0)**: define Sealpod as (1) an in-toto predicate for "sealed query snapshot", (2) an in-toto predicate for "approval for destination", and (3) an optional Croissant 1.1 / PROV-O JSON-LD export. This positions Sealpod as a profile on existing OpenSSF and MLCommons standards instead of a rival format, which increases the odds it becomes an "open standard". OpenSSF (OMS authors explicitly want dataset extensions) and the OASIS DPS TC are natural venues to socialize it.
- **Competitive risk**: the most plausible "redundancy" threat is a lakehouse vendor (Bauplan, lakeFS+DVC) adding signed exports and approval gates to its agent-branch workflow, or OMS adding a dataset profile. Neither was found as of Oct 2026.
- **Positioning nuance for the Dutch report**: Sealpod's distinctive claims are (a) the agent query as first-class signed provenance, (b) human approval cryptographically bound to content *and* destination, (c) verifiability after the data itself has been deleted (manifest + HMAC index), and (d) GDPR-aware crypto-shredding of the index. Generic "immutable, hashed, versioned datasets" is not distinctive.

### Gaps
- No hands-on test was done of whether `model-signing` / cosign can sign and verify a Sealpod-like directory (Parquet + manifest) out of the box.
- Did not check whether OpenSSF's AI/ML WG or the OASIS DPS TC have open work items on dataset signing or approval attestations that Sealpod could join.
- Commercial (closed) data-room and clean-room products (e.g. Snowflake/Databricks clean rooms, Delta Sharing) were out of scope and not assessed for approval-to-hash binding.
