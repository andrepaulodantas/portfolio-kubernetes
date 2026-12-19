export type ClusterEvent = {
  id: string;
  timestamp: string;
  type: "Normal" | "Warning";
  reason: string;
  message: string;
  involved_object: string;
  namespace: string | null;
};

export type NodeInfo = {
  name: string;
  role: "control-plane" | "worker";
  status: string;
  zone: string;
  instance_type: string;
  cpu_capacity_millicores: number;
  memory_capacity_mib: number;
  cpu_usage_millicores: number;
  memory_usage_mib: number;
  unschedulable: boolean;
  kubelet_version: string;
  pod_names: string[];
  cpuUtilization: number;
  memoryUtilization: number;
  podCount: number;
};

export type PodInfo = {
  name: string;
  namespace: string;
  deployment: string;
  replica_set: string;
  node: string;
  phase: string;
  ready: boolean;
  restarts: number;
  cpu_usage_millicores: number;
  memory_usage_mib: number;
  cpu_request_millicores: number;
  memory_request_mib: number;
  image: string;
  revision: number;
  role: "stable" | "canary";
  cpuUtilization: number;
  memoryUtilization: number;
};

export type DeploymentInfo = {
  name: string;
  namespace: string;
  replicas: number;
  ready_replicas: number;
  available_replicas: number;
  image: string;
  revision: number;
  strategy: string;
};

export type HpaInfo = {
  name: string;
  namespace: string;
  target_deployment: string;
  min_replicas: number;
  max_replicas: number;
  target_cpu_utilization: number;
  current_replicas: number;
  desired_replicas: number;
  current_cpu_utilization: number;
  last_scale_time: string | null;
};

export type ClusterSnapshot = {
  cluster: { name: string; version: string; region: string; tick: number };
  summary: {
    nodesReady: number;
    nodesTotal: number;
    podsRunning: number;
    podsTotal: number;
    deployments: number;
    cpuUtilization: number;
    memoryUtilization: number;
    hpaCount: number;
    requestsPerSecond: number;
  };
  nodes: NodeInfo[];
  deployments: DeploymentInfo[];
  pods: PodInfo[];
  hpas: HpaInfo[];
  events: ClusterEvent[];
  rollout: {
    status: string;
    strategy: string | null;
    deployment: string | null;
    from_image: string | null;
    to_image: string | null;
    progress_percent: number;
    canary_weight: number;
    message: string;
    updated_pods: number;
    total_pods: number;
  };
  drain: {
    status: string;
    node: string | null;
    evicted_pods: number;
    remaining_pods: number;
    message: string;
  };
  traffic: {
    spike_active: boolean;
    target_deployment: string | null;
    requests_per_second: number;
    remaining_seconds: number;
    message: string;
  };
  history: {
    cpu: { t: number; cpu: number; rps: number }[];
    replicas: { t: number; replicas: number; desired: number }[];
  };
};

export type ManifestAudit = {
  directory: string;
  fileCount: number;
  resourceCount: number;
  score: number;
  passed: number;
  failed: number;
  errors: number;
  warnings: number;
  status: "pass" | "fail";
  findings: {
    id: string;
    severity: string;
    resource: string;
    message: string;
    passed: boolean;
    source: string | null;
  }[];
  resources: {
    kind: string;
    name: string;
    namespace: string | null;
    source: string;
    apiVersion: string;
  }[];
  files: { name: string; content: string }[];
};
