/*
  Phase 5 reviewed migration draft. NOT EXECUTED.
  Apply only after Migration 001, ownership mapping, backup, and explicit approval.
  Includes Foreign Keys and tenant-scoped indexes for all 8 Phase 5 tables.
*/

SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID(N'dbo.document_metadata', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.document_metadata (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_document_metadata PRIMARY KEY,
        organization_id INT NOT NULL,
        document_id INT NOT NULL,
        uploaded_by NVARCHAR(255) NOT NULL,
        original_filename NVARCHAR(255) NOT NULL,
        mime_type NVARCHAR(150) NOT NULL,
        file_size INT NOT NULL,
        sha256_checksum CHAR(64) NOT NULL,
        lifecycle_status NVARCHAR(30) NOT NULL CONSTRAINT df_doc_meta_status DEFAULT 'uploaded',
        page_count INT NULL,
        created_at DATETIME2 NOT NULL CONSTRAINT df_doc_meta_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT fk_doc_meta_org FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id),
        CONSTRAINT fk_doc_meta_doc FOREIGN KEY (document_id) REFERENCES dbo.evidence(id),
        CONSTRAINT uq_document_metadata_document UNIQUE (document_id),
        CONSTRAINT uq_document_metadata_org_checksum UNIQUE (organization_id, sha256_checksum)
    );
    CREATE INDEX ix_doc_meta_org_status ON dbo.document_metadata(organization_id, lifecycle_status);
END;

IF OBJECT_ID(N'dbo.document_processing_runs', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.document_processing_runs (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_document_processing_runs PRIMARY KEY,
        organization_id INT NOT NULL,
        document_id INT NOT NULL,
        status NVARCHAR(20) NOT NULL CONSTRAINT df_processing_status DEFAULT 'pending',
        attempt INT NOT NULL CONSTRAINT df_processing_attempt DEFAULT 1,
        error_code NVARCHAR(80) NULL,
        error_message NVARCHAR(MAX) NULL,
        extractor_version NVARCHAR(80) NULL,
        started_at DATETIME2 NULL,
        finished_at DATETIME2 NULL,
        created_at DATETIME2 NOT NULL CONSTRAINT df_processing_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT fk_doc_runs_org FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id),
        CONSTRAINT fk_doc_runs_doc FOREIGN KEY (document_id) REFERENCES dbo.evidence(id)
    );
    CREATE INDEX ix_doc_runs_org_doc ON dbo.document_processing_runs(organization_id, document_id);
END;

IF OBJECT_ID(N'dbo.extracted_sections', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.extracted_sections (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_extracted_sections PRIMARY KEY,
        organization_id INT NOT NULL,
        document_id INT NOT NULL,
        page_number INT NULL,
        extracted_text NVARCHAR(MAX) NOT NULL,
        extraction_method NVARCHAR(40) NOT NULL,
        confidence DECIMAL(5,4) NULL,
        source_reference NVARCHAR(255) NULL,
        processing_timestamp DATETIME2 NOT NULL CONSTRAINT df_extracted_sections_timestamp DEFAULT SYSUTCDATETIME(),
        CONSTRAINT fk_ext_sec_org FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id),
        CONSTRAINT fk_ext_sec_doc FOREIGN KEY (document_id) REFERENCES dbo.evidence(id)
    );
    CREATE INDEX ix_ext_sec_org_doc ON dbo.extracted_sections(organization_id, document_id, page_number);
END;

IF OBJECT_ID(N'dbo.structured_extractions', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.structured_extractions (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_structured_extractions PRIMARY KEY,
        organization_id INT NOT NULL,
        document_id INT NOT NULL,
        document_type NVARCHAR(40) NOT NULL,
        payload_json NVARCHAR(MAX) NOT NULL,
        source_json NVARCHAR(MAX) NULL,
        confidence DECIMAL(5,4) NULL,
        extraction_model NVARCHAR(120) NULL,
        schema_version NVARCHAR(40) NOT NULL CONSTRAINT df_structured_schema DEFAULT '1',
        review_status NVARCHAR(20) NOT NULL CONSTRAINT df_structured_review DEFAULT 'pending',
        reviewed_by NVARCHAR(255) NULL,
        reviewed_at DATETIME2 NULL,
        created_at DATETIME2 NOT NULL CONSTRAINT df_structured_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT fk_struct_ext_org FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id),
        CONSTRAINT fk_struct_ext_doc FOREIGN KEY (document_id) REFERENCES dbo.evidence(id)
    );
    CREATE INDEX ix_struct_ext_org_doc ON dbo.structured_extractions(organization_id, document_id);
END;

IF OBJECT_ID(N'dbo.document_chunks', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.document_chunks (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_document_chunks PRIMARY KEY,
        organization_id INT NOT NULL,
        document_id INT NOT NULL,
        page_number INT NULL,
        chunk_hash CHAR(64) NOT NULL,
        chunk_text NVARCHAR(MAX) NOT NULL,
        embedding_model NVARCHAR(255) NOT NULL,
        embedding_dimension INT NOT NULL,
        vector_key NVARCHAR(255) NOT NULL,
        created_at DATETIME2 NOT NULL CONSTRAINT df_document_chunks_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT fk_doc_chunks_org FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id),
        CONSTRAINT fk_doc_chunks_doc FOREIGN KEY (document_id) REFERENCES dbo.evidence(id),
        CONSTRAINT uq_document_chunk_hash UNIQUE (organization_id, document_id, chunk_hash),
        CONSTRAINT uq_document_chunk_vector_key UNIQUE (vector_key)
    );
    CREATE INDEX ix_doc_chunks_org_doc ON dbo.document_chunks(organization_id, document_id);
END;

IF OBJECT_ID(N'dbo.ai_summaries', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ai_summaries (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_ai_summaries PRIMARY KEY,
        organization_id INT NOT NULL,
        document_id INT NULL,
        summary_type NVARCHAR(40) NOT NULL,
        summary_text NVARCHAR(MAX) NOT NULL,
        citations_json NVARCHAR(MAX) NOT NULL,
        model_name NVARCHAR(120) NOT NULL,
        prompt_version NVARCHAR(40) NOT NULL,
        approval_status NVARCHAR(20) NOT NULL CONSTRAINT df_ai_summary_approval DEFAULT 'ai_generated',
        generated_at DATETIME2 NOT NULL CONSTRAINT df_ai_summary_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT fk_ai_sum_org FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id),
        CONSTRAINT fk_ai_sum_doc FOREIGN KEY (document_id) REFERENCES dbo.evidence(id)
    );
    CREATE INDEX ix_ai_sum_org_type ON dbo.ai_summaries(organization_id, summary_type);
END;

IF OBJECT_ID(N'dbo.anomaly_findings', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.anomaly_findings (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_anomaly_findings PRIMARY KEY,
        organization_id INT NOT NULL,
        finding_key NVARCHAR(255) NOT NULL,
        severity NVARCHAR(20) NOT NULL,
        explanation NVARCHAR(MAX) NOT NULL,
        source_json NVARCHAR(MAX) NOT NULL,
        rule_version NVARCHAR(80) NOT NULL,
        status NVARCHAR(20) NOT NULL CONSTRAINT df_anomaly_status DEFAULT 'open',
        reviewed_by NVARCHAR(255) NULL,
        reviewed_at DATETIME2 NULL,
        detected_at DATETIME2 NOT NULL CONSTRAINT df_anomaly_detected DEFAULT SYSUTCDATETIME(),
        CONSTRAINT fk_anom_org FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id),
        CONSTRAINT uq_anomaly_finding_key UNIQUE (organization_id, finding_key)
    );
    CREATE INDEX ix_anom_org_status ON dbo.anomaly_findings(organization_id, status, severity);
END;

IF OBJECT_ID(N'dbo.ai_evaluation_runs', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ai_evaluation_runs (
        id INT IDENTITY(1,1) NOT NULL CONSTRAINT pk_ai_evaluation_runs PRIMARY KEY,
        organization_id INT NULL,
        dataset_version NVARCHAR(80) NOT NULL,
        model_name NVARCHAR(120) NULL,
        embedding_model NVARCHAR(255) NULL,
        metrics_json NVARCHAR(MAX) NOT NULL,
        failed_cases_json NVARCHAR(MAX) NOT NULL,
        recommendations NVARCHAR(MAX) NULL,
        evaluated_at DATETIME2 NOT NULL CONSTRAINT df_ai_evaluation_timestamp DEFAULT SYSUTCDATETIME(),
        CONSTRAINT fk_ai_eval_org FOREIGN KEY (organization_id) REFERENCES dbo.organizations(id)
    );
    CREATE INDEX ix_ai_eval_org ON dbo.ai_evaluation_runs(organization_id, evaluated_at);
END;

COMMIT TRANSACTION;
