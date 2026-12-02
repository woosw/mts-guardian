# EKS: 백엔드(FastAPI)·프런트엔드(Next.js)·Kafka(Strimzi)·모니터링. 시연 때만 켠다(enable_eks).
# 클러스터 안 애드온(ALB 컨트롤러·Strimzi·kube-prometheus-stack·External Secrets)은 Terraform 이 아니라
# 기존 Helm 차트로 배포한다 — Terraform 은 인프라까지만.
data "aws_iam_policy_document" "eks_assume" {
  statement {
    actions = ["sts:AssumeRole", "sts:TagSession"]
    principals {
      type        = "Service"
      identifiers = ["eks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "eks_cluster" {
  count              = var.enable_eks ? 1 : 0
  name               = "${local.prefix}-eks-cluster"
  assume_role_policy = data.aws_iam_policy_document.eks_assume.json
}

resource "aws_iam_role_policy_attachment" "eks_cluster" {
  count      = var.enable_eks ? 1 : 0
  role       = aws_iam_role.eks_cluster[0].name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

resource "aws_eks_cluster" "main" {
  count    = var.enable_eks ? 1 : 0
  name     = "${local.prefix}-eks"
  version  = var.eks_version
  role_arn = aws_iam_role.eks_cluster[0].arn

  access_config {
    authentication_mode                         = "API"
    bootstrap_cluster_creator_admin_permissions = true
  }

  vpc_config {
    subnet_ids              = module.spoke.eks_subnet_ids
    endpoint_private_access = true
    endpoint_public_access  = true # kubectl 접근용. 허용 대역은 변수로 좁힌다
    public_access_cidrs     = var.eks_public_access_cidrs
  }

  depends_on = [aws_iam_role_policy_attachment.eks_cluster]
}

# 노드: 스팟 t3.medium 2대 (KFP·KServe·MLflow 가 Databricks 로 빠져 가벼움)
data "aws_iam_policy_document" "ec2_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "eks_node" {
  count              = var.enable_eks ? 1 : 0
  name               = "${local.prefix}-eks-node"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

resource "aws_iam_role_policy_attachment" "eks_node" {
  for_each = var.enable_eks ? toset([
    "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy",
    "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy",
    "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly",
  ]) : toset([])
  role       = aws_iam_role.eks_node[0].name
  policy_arn = each.value
}

resource "aws_eks_node_group" "default" {
  count           = var.enable_eks ? 1 : 0
  cluster_name    = aws_eks_cluster.main[0].name
  node_group_name = "default"
  node_role_arn   = aws_iam_role.eks_node[0].arn
  subnet_ids      = module.spoke.eks_subnet_ids
  capacity_type   = var.eks_spot ? "SPOT" : "ON_DEMAND"
  instance_types  = var.eks_instance_types
  disk_size       = 30

  scaling_config {
    desired_size = var.eks_node_count
    min_size     = 0 # 비용 안전장치 Lambda 가 0 으로 줄일 수 있게
    max_size     = var.eks_node_count + 1
  }

  # 비용 안전장치가 desired 를 0 으로 바꿔도 다음 apply 가 되돌리지 않게
  lifecycle { ignore_changes = [scaling_config[0].desired_size] }

  depends_on = [aws_iam_role_policy_attachment.eks_node, module.spoke, module.hub]
}

# 애드온: 파드 IP(접두사 위임), DNS, Pod Identity, EBS(Kafka·Prometheus PVC)
resource "aws_eks_addon" "vpc_cni" {
  count        = var.enable_eks ? 1 : 0
  cluster_name = aws_eks_cluster.main[0].name
  addon_name   = "vpc-cni"
  configuration_values = jsonencode({
    env = { ENABLE_PREFIX_DELEGATION = "true", WARM_PREFIX_TARGET = "1" }
  })
}

resource "aws_eks_addon" "basic" {
  for_each     = var.enable_eks ? toset(["coredns", "kube-proxy", "eks-pod-identity-agent"]) : toset([])
  cluster_name = aws_eks_cluster.main[0].name
  addon_name   = each.value
  depends_on   = [aws_eks_node_group.default]
}

data "aws_iam_policy_document" "pod_identity_assume" {
  statement {
    actions = ["sts:AssumeRole", "sts:TagSession"]
    principals {
      type        = "Service"
      identifiers = ["pods.eks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ebs_csi" {
  count              = var.enable_eks ? 1 : 0
  name               = "${local.prefix}-ebs-csi"
  assume_role_policy = data.aws_iam_policy_document.pod_identity_assume.json
}

resource "aws_iam_role_policy_attachment" "ebs_csi" {
  count      = var.enable_eks ? 1 : 0
  role       = aws_iam_role.ebs_csi[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy"
}

resource "aws_eks_addon" "ebs_csi" {
  count        = var.enable_eks ? 1 : 0
  cluster_name = aws_eks_cluster.main[0].name
  addon_name   = "aws-ebs-csi-driver"
  pod_identity_association {
    role_arn        = aws_iam_role.ebs_csi[0].arn
    service_account = "ebs-csi-controller-sa"
  }
  depends_on = [aws_eks_addon.basic]
}

# 백엔드 파드 권한 (Pod Identity): 자기 SSM 비밀값 읽기 → External Secrets 대신 직접 읽어도 됨
resource "aws_iam_role" "backend" {
  count              = var.enable_eks ? 1 : 0
  name               = "${local.prefix}-backend"
  assume_role_policy = data.aws_iam_policy_document.pod_identity_assume.json
}

data "aws_iam_policy_document" "backend" {
  statement {
    actions   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    resources = ["arn:aws:ssm:${var.region}:${local.account_id}:parameter/${local.name}/${var.env}/*"]
  }
  statement {
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.data.arn}/*"]
  }
}

resource "aws_iam_role_policy" "backend" {
  count  = var.enable_eks ? 1 : 0
  name   = "app"
  role   = aws_iam_role.backend[0].id
  policy = data.aws_iam_policy_document.backend.json
}

resource "aws_eks_pod_identity_association" "backend" {
  count           = var.enable_eks ? 1 : 0
  cluster_name    = aws_eks_cluster.main[0].name
  namespace       = "mts"
  service_account = "mts-backend"
  role_arn        = aws_iam_role.backend[0].arn
}

# 사람(관리자) 접근: IAM Identity Center 역할 ARN 을 클러스터 관리자로
resource "aws_eks_access_entry" "admin" {
  count         = var.enable_eks && var.eks_admin_principal_arn != "" ? 1 : 0
  cluster_name  = aws_eks_cluster.main[0].name
  principal_arn = var.eks_admin_principal_arn
}

resource "aws_eks_access_policy_association" "admin" {
  count         = var.enable_eks && var.eks_admin_principal_arn != "" ? 1 : 0
  cluster_name  = aws_eks_cluster.main[0].name
  principal_arn = var.eks_admin_principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"
  access_scope { type = "cluster" }
  depends_on = [aws_eks_access_entry.admin]
}
