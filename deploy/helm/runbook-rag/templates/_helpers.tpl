{{- define "runbook-rag.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "runbook-rag.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{- define "runbook-rag.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "runbook-rag.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "runbook-rag.selectorLabels" -}}
app.kubernetes.io/name: {{ include "runbook-rag.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{- define "runbook-rag.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "runbook-rag.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{- define "runbook-rag.env" -}}
- name: RAG_LOG_LEVEL
  value: {{ .Values.config.logLevel | quote }}
- name: RAG_LOG_FORMAT
  value: {{ .Values.config.logFormat | quote }}
- name: RAG_EMBEDDING_PROVIDER
  value: {{ .Values.config.embeddingProvider | quote }}
- name: RAG_EMBEDDING_BASE_URL
  value: {{ .Values.config.embeddingBaseUrl | quote }}
- name: RAG_EMBEDDING_MODEL
  value: {{ .Values.config.embeddingModel | quote }}
- name: RAG_EMBEDDING_DIM
  value: {{ .Values.config.embeddingDim | quote }}
- name: RAG_LLM_PROVIDER
  value: {{ .Values.config.llmProvider | quote }}
- name: RAG_LLM_BASE_URL
  value: {{ .Values.config.llmBaseUrl | quote }}
- name: RAG_LLM_MODEL
  value: {{ .Values.config.llmModel | quote }}
- name: RAG_RETRIEVAL_TOP_K
  value: {{ .Values.config.retrievalTopK | quote }}
{{- end }}
