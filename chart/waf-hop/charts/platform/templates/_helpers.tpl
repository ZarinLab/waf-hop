{{- define "platform.security" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
runAsNonRoot: true
runAsUser: {{ . }}
runAsGroup: {{ . }}
capabilities: {drop: ["ALL"]}
{{- end }}
{{- define "platform.claim" -}}
{{ default (printf "%s-data" .Release.Name) .Values.storage.existingClaim }}
{{- end }}
{{- define "platform.pull" -}}
{{ ternary "IfNotPresent" "Never" .Values.pullImages }}
{{- end }}
