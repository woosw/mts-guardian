#!/usr/bin/env bash
# KFP UI를 http://localhost:8090 으로 연결 (8080/8081은 kind 포트 매핑이 사용)
# 이 프로세스가 떠 있는 동안 WSL도 유휴 종료되지 않는다.
kubectl port-forward -n kubeflow svc/ml-pipeline-ui 8090:80 --address 127.0.0.1
