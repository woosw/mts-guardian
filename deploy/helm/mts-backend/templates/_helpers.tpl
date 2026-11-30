{{- define "mtsb.image" -}}{{ .Values.image.repository }}:{{ .Values.image.tag }}{{- end -}}

{{- define "mtsb.labels" -}}
app.kubernetes.io/part-of: mts-guardian
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end -}}

{{/* 파드 공통: 보안, pull secret */}}
{{- define "mtsb.podCommon" -}}
{{- with .Values.imagePullSecrets }}
imagePullSecrets: {{ toYaml . | nindent 2 }}
{{- end }}
securityContext: {{ toYaml .Values.podSecurityContext | nindent 2 }}
{{- end -}}

{{/* 컨테이너 공통 env */}}
{{- define "mtsb.env" -}}
envFrom:
  - configMapRef: { name: {{ .Release.Name }}-env }
  - secretRef: { name: {{ .Values.db.secretName }} }
{{- if .Values.llm.appKeySecret.name }}
env:
  - name: LLM_API_KEY
    valueFrom:
      secretKeyRef: { name: {{ .Values.llm.appKeySecret.name }}, key: {{ .Values.llm.appKeySecret.key }} }
{{- end }}
securityContext: {{ toYaml .Values.containerSecurityContext | nindent 2 }}
{{- end -}}
