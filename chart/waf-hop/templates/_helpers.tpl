{{- define "hop.labels" -}}
app.kubernetes.io/name: waf-hop
app.kubernetes.io/instance: {{ .Release.Name | quote }}
{{- end }}
{{- define "hop.name" -}}
{{- if contains "." .Release.Name }}{{ fail "Use a release name without dots" }}{{ end -}}
{{- printf "hop-%s" .Release.Name -}}
{{- end }}

{{- define "hop.siteLabels" -}}
{{- $workload := first . -}}
{{- $chart := (last .).Chart -}}
{{- merge (dict "helm.sh/chart" (printf "%s-%s" $chart.Name $chart.Version)) $workload.labels | toJson -}}
{{- end -}}

{{- define "hop.siteVolumes" -}}
{{- $site := first . -}}
{{- $role := last . -}}
{{- $volumes := (index . 1).volumes -}}
{{- $claims := 0 -}}
{{- range $volume := $volumes -}}
  {{- with $volume.persistentVolumeClaim -}}
    {{- $claims = add1 $claims -}}
    {{- if or (ne .claimName $site.claim.metadata.name) (ne (default false .readOnly) (eq $role "backup")) -}}
      {{- fail "storage owns the learning claim and only backup may mount it read-only" -}}
    {{- end -}}
  {{- end -}}
{{- end -}}
{{- if ne (int $claims) (ternary 1 0 (has $role (list "backup" "storage"))) -}}
  {{- fail "only storage and backup must mount one learning claim each" -}}
{{- end -}}
{{- toJson $volumes -}}
{{- end -}}

{{- define "tuning.client" -}}
{{ printf "%s-meter-%s" .Release.Name (printf "%s%s" (.Files.Get "tuning/settings.py") (.Files.Get "tuning/collect.py") | sha256sum | trunc 10) }}
{{- end -}}
