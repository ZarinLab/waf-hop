{{- define "hop.labels" -}}
app.kubernetes.io/name: waf-hop
app.kubernetes.io/instance: {{ .Release.Name | quote }}
{{- end }}
{{- define "hop.name" -}}
{{- if contains "." .Release.Name }}{{ fail "Use a release name without dots" }}{{ end -}}
{{- printf "hop-%s" .Release.Name -}}
{{- end }}
