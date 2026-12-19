{{/*
Expand the chart name.
*/}}
{{- define "kubepulse.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
Common labels
*/}}
{{- define "kubepulse.labels" -}}
app.kubernetes.io/name: {{ include "kubepulse.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{- end -}}

{{/*
API labels
*/}}
{{- define "kubepulse.api.labels" -}}
{{ include "kubepulse.labels" . }}
app.kubernetes.io/component: api
{{- end -}}

{{/*
Console labels
*/}}
{{- define "kubepulse.console.labels" -}}
{{ include "kubepulse.labels" . }}
app.kubernetes.io/component: console
{{- end -}}

{{/*
API selector labels
*/}}
{{- define "kubepulse.api.selectorLabels" -}}
app.kubernetes.io/name: {{ include "kubepulse.name" . }}
app.kubernetes.io/component: api
{{- end -}}

{{/*
Console selector labels
*/}}
{{- define "kubepulse.console.selectorLabels" -}}
app.kubernetes.io/name: {{ include "kubepulse.name" . }}
app.kubernetes.io/component: console
{{- end -}}
