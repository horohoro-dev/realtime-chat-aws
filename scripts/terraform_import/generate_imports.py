#!/usr/bin/env python3
"""空の state で作った plan から、今ある AWS のリソースを取り込む import ブロックを作る。

plan で「作る」となったリソースごとに、AWS の読み取りの API で ID を調べ、
`import { to = ..., id = ... }` を書き出す。見つからないリソースと、import できない種類は、
ファイルの末尾と標準エラーに一覧で出す。

使い方は docs/operations/terraform-local.md にある。AWS の CLI（v2）を使い、
認証情報は環境変数（AWS_PROFILE など）から読む。

    terraform plan -out=empty.tfplan
    terraform show -json empty.tfplan > empty-plan.json
    python3 scripts/terraform_import/generate_imports.py empty-plan.json -o imports.tf

書き出すファイルには、アカウント ID の入った ARN が入る。コミットしない。
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

# AWS の CLI が、対象がないときに返すエラーの名前
NOT_FOUND_MARKERS = (
    "NoSuchEntity",
    "NoSuchBucket",
    "NoSuchBucketPolicy",
    "NoSuchCORSConfiguration",
    "NoSuchLifecycleConfiguration",
    "NoSuchPublicAccessBlockConfiguration",
    "OwnershipControlsNotFoundError",
    "NotFound",
    "ResourceNotFoundException",
    "DBInstanceNotFound",
    "DBSubnetGroupNotFoundFault",
    "DBParameterGroupNotFound",
    "ParameterNotFound",
    "RepositoryNotFoundException",
    "LifecyclePolicyNotFoundException",
    "RepositoryPolicyNotFoundException",
    "LoadBalancerNotFound",
    "TargetGroupNotFound",
    "NoSuchFunctionExists",
    "NoSuchHostedZone",
    "ServerlessCacheNotFoundFault",
    "ClusterNotFoundException",
)

# import ブロックで取り込めない種類。作っても、AWS には何も変えない
NOT_IMPORTABLE = {
    "aws_acm_certificate_validation": (
        "検証が終わるのを待つだけのリソースで、作っても AWS は変わらない"
    ),
    "aws_main_route_table_association": (
        "import に対応していない。作るときは、今のメインのルートテーブルを同じものに付け直すだけ"
    ),
}


class NotFoundError(Exception):
    """AWS に対象のリソースがない。"""


class AwsCliError(Exception):
    """AWS の CLI が、対象がない以外の理由で失敗した。"""


@dataclass(frozen=True)
class Change:
    address: str
    module_address: str
    type: str
    name: str
    index: Any
    after: dict[str, Any]


@cache
def aws(*args: str, region: str | None = None) -> dict[str, Any]:
    cmd = ["aws", *args, "--output", "json"]
    if region:
        cmd += ["--region", region]
    result = subprocess.run(  # noqa: S603  実行するのは aws コマンドだけ。引数はリストで渡し、シェルを通さない
        cmd, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        stderr = result.stderr.strip()
        if any(marker in stderr for marker in NOT_FOUND_MARKERS):
            raise NotFoundError(stderr)
        raise AwsCliError(f"{' '.join(cmd)}: {stderr}")
    return json.loads(result.stdout) if result.stdout.strip() else {}


def only(items: list[Any], what: str) -> Any:
    if not items:
        raise NotFoundError(what)
    if len(items) > 1:
        raise AwsCliError(f"{what} が {len(items)} 件ある。1つに絞れない")
    return items[0]


class Generator:
    def __init__(self, plan: dict[str, Any]) -> None:
        self.default_region = (
            plan.get("configuration", {})
            .get("provider_config", {})
            .get("aws", {})
            .get("expressions", {})
            .get("region", {})
            .get("constant_value")
        )
        if not self.default_region:
            raise SystemExit("plan の provider の設定から region を読めない")
        self.config_root = plan.get("configuration", {}).get("root_module", {})
        self.changes: dict[str, Change] = {}
        self.creates: list[Change] = []
        for rc in plan.get("resource_changes", []):
            if rc.get("mode") != "managed":
                continue
            change = Change(
                address=rc["address"],
                module_address=rc.get("module_address", ""),
                type=rc["type"],
                name=rc["name"],
                index=rc.get("index"),
                after=rc["change"].get("after") or {},
            )
            self.changes[change.address] = change
            if rc["change"]["actions"] == ["create"]:
                self.creates.append(change)
        self._resolved: dict[str, str] = {}
        self._attrs: dict[str, dict[str, str]] = {}

    def account_id(self) -> str:
        return aws("sts", "get-caller-identity")["Account"]

    def region_of(self, change: Change) -> str:
        region = change.after.get("region")
        return region if isinstance(region, str) and region else self.default_region

    # ---- 設定の参照をたどる ----

    def _config_module(self, module_address: str) -> dict[str, Any]:
        module = self.config_root
        for name in re.findall(r"module\.([^.\[]+)", module_address):
            module = module["module_calls"][name]["module"]
        return module

    def referenced(self, change: Change, attr: str) -> Change:
        """change の引数 attr が参照する、同じモジュールのリソースを返す。"""
        module = self._config_module(change.module_address)
        own = f"{change.type}.{change.name}"
        resources = [r for r in module.get("resources", []) if r["address"] == own]
        expressions = resources[0].get("expressions", {}) if resources else {}
        refs = expressions.get(attr, {}).get("references", [])
        prefix = f"{change.module_address}." if change.module_address else ""
        for ref in refs:
            m = re.match(r"^(aws_[a-z0-9_]+)\.([a-z0-9_]+)(?:\[([^\]]+)\])?", ref)
            if not m:
                continue
            rtype, rname, rindex = m.groups()
            base = f"{prefix}{rtype}.{rname}"
            # 添字が定数でない参照（private[each.key] など）は、plan の JSON では
            # 添字のない形になる。そのときは、自分と同じ添字のインスタンスを探す
            if rindex is None or rindex == "each.key":
                candidates = [base, f"{base}[{json.dumps(change.index)}]"]
            else:
                candidates = [f"{base}[{rindex}]"]
            for address in candidates:
                if address in self.changes:
                    return self.changes[address]
        raise AwsCliError(
            f"{change.address} の {attr} が参照するリソースを、plan から見つけられない"
        )

    def resolve(self, change: Change) -> str:
        if change.address not in self._resolved:
            resolver = RESOLVERS.get(change.type)
            if resolver is None:
                raise AwsCliError(f"{change.type} の ID の調べ方がない")
            self._resolved[change.address] = resolver(self, change)
        return self._resolved[change.address]

    def attr(self, change: Change, key: str) -> str:
        self.resolve(change)
        return self._attrs[change.address][key]

    def set_attr(self, change: Change, key: str, value: str) -> None:
        self._attrs.setdefault(change.address, {})[key] = value

    # ---- 書き出し ----

    def import_id(self, change: Change) -> str:
        raw = self.resolve(change)
        region = change.after.get("region")
        if isinstance(region, str) and region and region != self.default_region:
            return f"{raw}@{region}"
        return raw

    def generate(self) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
        imports: list[tuple[str, str]] = []
        skipped: list[tuple[str, str]] = []
        for change in sorted(self.creates, key=lambda c: c.address):
            if change.type in NOT_IMPORTABLE:
                skipped.append((change.address, NOT_IMPORTABLE[change.type]))
                continue
            try:
                imports.append((change.address, self.import_id(change)))
            except NotFoundError:
                skipped.append((change.address, "AWS に見つからない。apply で作られる"))
            except AwsCliError as e:
                skipped.append((change.address, f"調べられない: {e}"))
        return imports, skipped


def name_tag(change: Change) -> str:
    tags = change.after.get("tags") or {}
    if "Name" not in tags:
        raise AwsCliError(f"{change.address} に Name のタグがない")
    return tags["Name"]


def ec2_by_name_tag(gen: Generator, change: Change, op: str, key: str, id_key: str) -> str:
    out = aws(
        "ec2",
        op,
        "--filters",
        f"Name=tag:Name,Values={name_tag(change)}",
        region=gen.region_of(change),
    )
    return only(out[key], f"Name が {name_tag(change)} の {change.type}")[id_key]


# ---- VPC ----


def resolve_route_table_association(gen: Generator, change: Change) -> str:
    rtb_id = gen.resolve(gen.referenced(change, "route_table_id"))
    region = gen.region_of(change)
    rtb = aws("ec2", "describe-route-tables", "--route-table-ids", rtb_id, region=region)
    subnet_ids = [
        a["SubnetId"] for a in rtb["RouteTables"][0].get("Associations", []) if a.get("SubnetId")
    ]
    if not subnet_ids:
        raise NotFoundError(f"{rtb_id} に付いたサブネット")
    subnets = aws("ec2", "describe-subnets", "--subnet-ids", *subnet_ids, region=region)["Subnets"]
    # for_each のキーは AZ の末尾（1a、1c）
    matched = [s for s in subnets if s["AvailabilityZone"].endswith(str(change.index))]
    subnet = only(matched, f"{rtb_id} に付いた、AZ が {change.index} のサブネット")
    return f"{subnet['SubnetId']}/{rtb_id}"


def resolve_security_group(gen: Generator, change: Change) -> str:
    out = aws(
        "ec2",
        "describe-security-groups",
        "--filters",
        f"Name=group-name,Values={change.after['name']}",
        region=gen.region_of(change),
    )
    return only(out["SecurityGroups"], f"名前が {change.after['name']} の SG")["GroupId"]


def resolve_security_group_rule(gen: Generator, change: Change) -> str:
    sg_id = gen.resolve(gen.referenced(change, "security_group_id"))
    out = aws(
        "ec2",
        "describe-security-group-rules",
        "--filters",
        f"Name=group-id,Values={sg_id}",
        region=gen.region_of(change),
    )
    is_egress = change.type.endswith("egress_rule")
    a = change.after
    expected = {
        "Description": a.get("description"),
        "IpProtocol": a.get("ip_protocol"),
        "FromPort": a.get("from_port"),
        "ToPort": a.get("to_port"),
        "CidrIpv4": a.get("cidr_ipv4"),
    }
    matched = [
        r
        for r in out["SecurityGroupRules"]
        if r["IsEgress"] == is_egress
        and all(r.get(k) == v for k, v in expected.items() if v is not None)
    ]
    return only(matched, f"{sg_id} の {change.address} に合うルール")["SecurityGroupRuleId"]


def resolve_instance(gen: Generator, change: Change) -> str:
    out = aws(
        "ec2",
        "describe-instances",
        "--filters",
        f"Name=tag:Name,Values={name_tag(change)}",
        "Name=instance-state-name,Values=pending,running,stopping,stopped",
        region=gen.region_of(change),
    )
    instances = [i for r in out["Reservations"] for i in r["Instances"]]
    return only(instances, f"Name が {name_tag(change)} のインスタンス")["InstanceId"]


# ---- IAM ----


def resolve_iam_role(_gen: Generator, change: Change) -> str:
    aws("iam", "get-role", "--role-name", change.after["name"])
    return change.after["name"]


def resolve_iam_role_policy(gen: Generator, change: Change) -> str:
    role = gen.resolve(gen.referenced(change, "role"))
    name = change.after["name"]
    aws("iam", "get-role-policy", "--role-name", role, "--policy-name", name)
    return f"{role}:{name}"


def resolve_iam_role_policy_attachment(gen: Generator, change: Change) -> str:
    role = change.after.get("role") or gen.resolve(gen.referenced(change, "role"))
    policy_arn = change.after["policy_arn"]
    out = aws("iam", "list-attached-role-policies", "--role-name", role)
    if policy_arn not in [p["PolicyArn"] for p in out["AttachedPolicies"]]:
        raise NotFoundError(f"{role} に付いた {policy_arn}")
    return f"{role}/{policy_arn}"


def resolve_iam_instance_profile(_gen: Generator, change: Change) -> str:
    aws("iam", "get-instance-profile", "--instance-profile-name", change.after["name"])
    return change.after["name"]


def resolve_oidc_provider(gen: Generator, change: Change) -> str:
    host = re.sub(r"^https://", "", change.after["url"])
    arn = f"arn:aws:iam::{gen.account_id()}:oidc-provider/{host}"
    arns = [
        p["Arn"] for p in aws("iam", "list-open-id-connect-providers")["OpenIDConnectProviderList"]
    ]
    if arn not in arns:
        raise NotFoundError(arn)
    return arn


# ---- RDS、ElastiCache、ECS、ECR ----


def by_name(service: str, op: str, flag: str, key: str = "name") -> Callable[..., str]:
    def resolver(gen: Generator, change: Change) -> str:
        value = change.after[key]
        aws(service, op, flag, value, region=gen.region_of(change))
        return value

    return resolver


def resolve_ecs_cluster(gen: Generator, change: Change) -> str:
    name = change.after.get("name") or change.after["cluster_name"]
    out = aws("ecs", "describe-clusters", "--clusters", name, region=gen.region_of(change))
    if not [c for c in out["clusters"] if c["status"] == "ACTIVE"]:
        raise NotFoundError(f"ECS のクラスター {name}")
    return name


# ---- ELB ----


def resolve_lb(gen: Generator, change: Change) -> str:
    out = aws(
        "elbv2",
        "describe-load-balancers",
        "--names",
        change.after["name"],
        region=gen.region_of(change),
    )
    return only(out["LoadBalancers"], change.after["name"])["LoadBalancerArn"]


def resolve_lb_target_group(gen: Generator, change: Change) -> str:
    out = aws(
        "elbv2",
        "describe-target-groups",
        "--names",
        change.after["name"],
        region=gen.region_of(change),
    )
    return only(out["TargetGroups"], change.after["name"])["TargetGroupArn"]


def resolve_lb_listener(gen: Generator, change: Change) -> str:
    lb_arn = gen.resolve(gen.referenced(change, "load_balancer_arn"))
    out = aws(
        "elbv2", "describe-listeners", "--load-balancer-arn", lb_arn, region=gen.region_of(change)
    )
    matched = [li for li in out["Listeners"] if li["Port"] == change.after["port"]]
    return only(matched, f"{lb_arn} のポート {change.after['port']} のリスナー")["ListenerArn"]


# ---- S3 ----


def resolve_s3_bucket(_gen: Generator, change: Change) -> str:
    bucket = change.after.get("bucket")
    if bucket:
        aws("s3api", "head-bucket", "--bucket", bucket)
        return bucket
    prefix = change.after["bucket_prefix"]
    names = [
        b["Name"] for b in aws("s3api", "list-buckets")["Buckets"] if b["Name"].startswith(prefix)
    ]
    return only(names, f"名前が {prefix} で始まるバケット")


def s3_sub(op: str | None) -> Callable[..., str]:
    def resolver(gen: Generator, change: Change) -> str:
        bucket = gen.resolve(gen.referenced(change, "bucket"))
        if op:
            aws("s3api", op, "--bucket", bucket)
        return bucket

    return resolver


# ---- CloudFront、WAF ----


def resolve_cloudfront_oac(_gen: Generator, change: Change) -> str:
    items = (
        aws("cloudfront", "list-origin-access-controls")["OriginAccessControlList"].get("Items")
        or []
    )
    return only([i for i in items if i["Name"] == change.after["name"]], change.after["name"])["Id"]


def resolve_cloudfront_function(_gen: Generator, change: Change) -> str:
    aws("cloudfront", "describe-function", "--name", change.after["name"])
    return change.after["name"]


def resolve_cloudfront_vpc_origin(_gen: Generator, change: Change) -> str:
    name = change.after["vpc_origin_endpoint_config"][0]["name"]
    items = aws("cloudfront", "list-vpc-origins")["VpcOriginList"].get("Items") or []
    return only([i for i in items if i["Name"] == name], f"VPC オリジン {name}")["Id"]


def resolve_cloudfront_distribution(_gen: Generator, change: Change) -> str:
    alias = change.after["aliases"][0]
    items = aws("cloudfront", "list-distributions")["DistributionList"].get("Items") or []
    matched = [i for i in items if alias in (i.get("Aliases", {}).get("Items") or [])]
    return only(matched, f"別名が {alias} のディストリビューション")["Id"]


def resolve_wafv2_web_acl(gen: Generator, change: Change) -> str:
    scope = change.after["scope"]
    out = aws("wafv2", "list-web-acls", "--scope", scope, region=gen.region_of(change))
    acl = only(
        [a for a in out["WebACLs"] if a["Name"] == change.after["name"]], change.after["name"]
    )
    gen.set_attr(change, "arn", acl["ARN"])
    return f"{acl['Id']}/{acl['Name']}/{scope}"


def resolve_wafv2_logging(gen: Generator, change: Change) -> str:
    arn = gen.attr(gen.referenced(change, "resource_arn"), "arn")
    aws("wafv2", "get-logging-configuration", "--resource-arn", arn, region=gen.region_of(change))
    return arn


# ---- CloudWatch Logs、EventBridge ----


def resolve_log_group(gen: Generator, change: Change) -> str:
    name = change.after["name"]
    out = aws(
        "logs", "describe-log-groups", "--log-group-name-prefix", name, region=gen.region_of(change)
    )
    return only([g for g in out["logGroups"] if g["logGroupName"] == name], f"ロググループ {name}")[
        "logGroupName"
    ]


def resolve_event_rule(gen: Generator, change: Change) -> str:
    aws("events", "describe-rule", "--name", change.after["name"], region=gen.region_of(change))
    return change.after["name"]


def resolve_event_target(gen: Generator, change: Change) -> str:
    rule = change.after.get("rule") or gen.resolve(gen.referenced(change, "rule"))
    out = aws("events", "list-targets-by-rule", "--rule", rule, region=gen.region_of(change))
    targets = out["Targets"]
    if change.after.get("arn"):
        targets = [t for t in targets if t["Arn"] == change.after["arn"]]
    return f"{rule}/{only(targets, f'ルール {rule} のターゲット')['Id']}"


# ---- ACM、Route 53 ----


def resolve_acm_certificate(gen: Generator, change: Change) -> str:
    domain = change.after["domain_name"]
    out = aws("acm", "list-certificates", region=gen.region_of(change))
    matched = [
        c
        for c in out["CertificateSummaryList"]
        if c["DomainName"] == domain and c.get("Status") == "ISSUED"
    ]
    return only(matched, f"{domain} の発行済みの証明書")["CertificateArn"]


@cache
def public_zones() -> list[tuple[str, str]]:
    zones = aws("route53", "list-hosted-zones")["HostedZones"]
    return [
        (z["Name"].rstrip("."), z["Id"].removeprefix("/hostedzone/"))
        for z in zones
        if not z.get("Config", {}).get("PrivateZone")
    ]


def zone_for(record_name: str) -> str:
    matched = [
        (n, z) for n, z in public_zones() if record_name == n or record_name.endswith(f".{n}")
    ]
    if not matched:
        raise NotFoundError(f"{record_name} のホストゾーン")
    return max(matched, key=lambda m: len(m[0]))[1]


def resolve_route53_zone(_gen: Generator, change: Change) -> str:
    name = change.after["name"].rstrip(".")
    return only([z for n, z in public_zones() if n == name], f"ホストゾーン {name}")


def resolve_route53_record(gen: Generator, change: Change) -> str:
    name = change.after.get("name")
    rtype = change.after.get("type")
    if not name:
        # ACM の検証のレコード。for_each のキーは証明書のドメイン名
        cert_change = gen.changes[f"{change.module_address}.aws_acm_certificate.main"]
        cert_arn = gen.resolve(cert_change)
        cert = aws(
            "acm",
            "describe-certificate",
            "--certificate-arn",
            cert_arn,
            region=gen.region_of(cert_change),
        )["Certificate"]
        options = [o for o in cert["DomainValidationOptions"] if o["DomainName"] == change.index]
        record = only(options, f"{cert_arn} の {change.index} の検証のレコード")["ResourceRecord"]
        name, rtype = record["Name"], record["Type"]
    name = name.rstrip(".").lower()
    zone = zone_for(name)
    out = aws(
        "route53",
        "list-resource-record-sets",
        "--hosted-zone-id",
        zone,
        "--start-record-name",
        name,
        "--start-record-type",
        rtype,
        "--max-items",
        "1",
    )
    sets = [
        s
        for s in out["ResourceRecordSets"]
        if s["Name"].rstrip(".").lower() == name and s["Type"] == rtype
    ]
    only(sets, f"{name} の {rtype} のレコード")
    return f"{zone}_{name}_{rtype}"


# ---- Cognito ----


def resolve_cognito_user_pool(gen: Generator, change: Change) -> str:
    out = aws("cognito-idp", "list-user-pools", "--max-results", "60", region=gen.region_of(change))
    pools = [p for p in out["UserPools"] if p["Name"] == change.after["name"]]
    return only(pools, f"利用者のプール {change.after['name']}")["Id"]


def resolve_cognito_client(gen: Generator, change: Change) -> str:
    pool = gen.resolve(gen.referenced(change, "user_pool_id"))
    out = aws(
        "cognito-idp",
        "list-user-pool-clients",
        "--user-pool-id",
        pool,
        region=gen.region_of(change),
    )
    clients = [c for c in out["UserPoolClients"] if c["ClientName"] == change.after["name"]]
    client_id = only(clients, f"アプリのクライアント {change.after['name']}")["ClientId"]
    gen.set_attr(change, "pool", pool)
    gen.set_attr(change, "client", client_id)
    return f"{pool}/{client_id}"


def resolve_cognito_domain(gen: Generator, change: Change) -> str:
    domain = change.after["domain"]
    out = aws(
        "cognito-idp", "describe-user-pool-domain", "--domain", domain, region=gen.region_of(change)
    )
    if not out.get("DomainDescription", {}).get("Domain"):
        raise NotFoundError(f"Cognito のドメイン {domain}")
    return domain


def resolve_cognito_branding(gen: Generator, change: Change) -> str:
    client_change = gen.referenced(change, "client_id")
    pool = gen.attr(client_change, "pool")
    client_id = gen.attr(client_change, "client")
    out = aws(
        "cognito-idp",
        "describe-managed-login-branding-by-client",
        "--user-pool-id",
        pool,
        "--client-id",
        client_id,
        region=gen.region_of(change),
    )
    return f"{pool},{out['ManagedLoginBranding']['ManagedLoginBrandingId']}"


# ---- Secrets Manager、SSM ----


def resolve_secret(gen: Generator, change: Change) -> str:
    out = aws(
        "secretsmanager",
        "describe-secret",
        "--secret-id",
        change.after["name"],
        region=gen.region_of(change),
    )
    return out["ARN"]


def resolve_secret_version(gen: Generator, change: Change) -> str:
    arn = gen.resolve(gen.referenced(change, "secret_id"))
    out = aws(
        "secretsmanager",
        "list-secret-version-ids",
        "--secret-id",
        arn,
        region=gen.region_of(change),
    )
    current = [v for v in out["Versions"] if "AWSCURRENT" in v.get("VersionStages", [])]
    return f"{arn}|{only(current, f'{arn} の AWSCURRENT の版')['VersionId']}"


# ---- Scheduler、Lambda ----


def resolve_schedule(gen: Generator, change: Change) -> str:
    group = change.after["group_name"]
    aws(
        "scheduler",
        "get-schedule",
        "--group-name",
        group,
        "--name",
        change.after["name"],
        region=gen.region_of(change),
    )
    return f"{group}/{change.after['name']}"


def resolve_lambda_permission(gen: Generator, change: Change) -> str:
    function = change.after["function_name"]
    sid = change.after["statement_id"]
    out = aws("lambda", "get-policy", "--function-name", function, region=gen.region_of(change))
    statements = json.loads(out["Policy"])["Statement"]
    only([s for s in statements if s.get("Sid") == sid], f"{function} の {sid}")
    return f"{function}/{sid}"


# ---- GuardDuty、Backup、SNS、Chatbot ----


def resolve_malware_protection_plan(gen: Generator, change: Change) -> str:
    region = gen.region_of(change)
    bucket = change.after["protected_resource"][0]["s3_bucket"][0]["bucket_name"]
    plans = aws("guardduty", "list-malware-protection-plans", region=region)[
        "MalwareProtectionPlans"
    ]
    matched = []
    for p in plans:
        plan_id = p["MalwareProtectionPlanId"]
        detail = aws(
            "guardduty",
            "get-malware-protection-plan",
            "--malware-protection-plan-id",
            plan_id,
            region=region,
        )
        if detail.get("ProtectedResource", {}).get("S3Bucket", {}).get("BucketName") == bucket:
            matched.append(plan_id)
    return only(matched, f"バケット {bucket} の保護の計画")


def resolve_backup_vault_lock(gen: Generator, change: Change) -> str:
    name = change.after["backup_vault_name"]
    out = aws(
        "backup", "describe-backup-vault", "--backup-vault-name", name, region=gen.region_of(change)
    )
    if out.get("MinRetentionDays") is None:
        raise NotFoundError(f"{name} のロック")
    return name


def resolve_backup_plan(gen: Generator, change: Change) -> str:
    out = aws("backup", "list-backup-plans", region=gen.region_of(change))
    plans = [p for p in out["BackupPlansList"] if p["BackupPlanName"] == change.after["name"]]
    return only(plans, f"バックアップの計画 {change.after['name']}")["BackupPlanId"]


def resolve_backup_selection(gen: Generator, change: Change) -> str:
    plan_id = gen.resolve(gen.referenced(change, "plan_id"))
    out = aws(
        "backup",
        "list-backup-selections",
        "--backup-plan-id",
        plan_id,
        region=gen.region_of(change),
    )
    name = change.after["name"]
    selections = [s for s in out["BackupSelectionsList"] if s["SelectionName"] == name]
    selection_id = only(selections, f"バックアップの計画 {plan_id} の選択 {name}")["SelectionId"]
    return f"{plan_id}|{selection_id}"


def resolve_sns_topic(gen: Generator, change: Change) -> str:
    region = gen.region_of(change)
    arn = f"arn:aws:sns:{region}:{gen.account_id()}:{change.after['name']}"
    aws("sns", "get-topic-attributes", "--topic-arn", arn, region=region)
    return arn


def resolve_sns_topic_policy(gen: Generator, change: Change) -> str:
    return gen.resolve(gen.referenced(change, "arn"))


def resolve_chatbot(gen: Generator, change: Change) -> str:
    out = aws("chatbot", "describe-slack-channel-configurations", region=gen.region_of(change))
    name = change.after["configuration_name"]
    configs = [c for c in out["SlackChannelConfigurations"] if c["ConfigurationName"] == name]
    return only(configs, f"Slack のチャンネルの設定 {name}")["ChatConfigurationArn"]


RESOLVERS: dict[str, Callable[[Generator, Change], str]] = {
    "aws_vpc": lambda g, c: ec2_by_name_tag(g, c, "describe-vpcs", "Vpcs", "VpcId"),
    "aws_subnet": lambda g, c: ec2_by_name_tag(g, c, "describe-subnets", "Subnets", "SubnetId"),
    "aws_internet_gateway": lambda g, c: ec2_by_name_tag(
        g, c, "describe-internet-gateways", "InternetGateways", "InternetGatewayId"
    ),
    "aws_route_table": lambda g, c: ec2_by_name_tag(
        g, c, "describe-route-tables", "RouteTables", "RouteTableId"
    ),
    "aws_route_table_association": resolve_route_table_association,
    "aws_vpc_endpoint": lambda g, c: ec2_by_name_tag(
        g, c, "describe-vpc-endpoints", "VpcEndpoints", "VpcEndpointId"
    ),
    "aws_security_group": resolve_security_group,
    "aws_vpc_security_group_ingress_rule": resolve_security_group_rule,
    "aws_vpc_security_group_egress_rule": resolve_security_group_rule,
    "aws_instance": resolve_instance,
    "aws_iam_role": resolve_iam_role,
    "aws_iam_role_policy": resolve_iam_role_policy,
    "aws_iam_role_policy_attachment": resolve_iam_role_policy_attachment,
    "aws_iam_instance_profile": resolve_iam_instance_profile,
    "aws_iam_openid_connect_provider": resolve_oidc_provider,
    "aws_db_subnet_group": by_name("rds", "describe-db-subnet-groups", "--db-subnet-group-name"),
    "aws_db_parameter_group": by_name(
        "rds", "describe-db-parameter-groups", "--db-parameter-group-name"
    ),
    "aws_db_instance": by_name(
        "rds", "describe-db-instances", "--db-instance-identifier", "identifier"
    ),
    "aws_elasticache_serverless_cache": by_name(
        "elasticache", "describe-serverless-caches", "--serverless-cache-name"
    ),
    "aws_ecs_cluster": resolve_ecs_cluster,
    "aws_ecs_cluster_capacity_providers": resolve_ecs_cluster,
    "aws_ecr_repository": by_name("ecr", "describe-repositories", "--repository-names"),
    "aws_ecr_lifecycle_policy": by_name(
        "ecr", "get-lifecycle-policy", "--repository-name", "repository"
    ),
    "aws_ecr_repository_policy": by_name(
        "ecr", "get-repository-policy", "--repository-name", "repository"
    ),
    "aws_lb": resolve_lb,
    "aws_lb_target_group": resolve_lb_target_group,
    "aws_lb_listener": resolve_lb_listener,
    "aws_s3_bucket": resolve_s3_bucket,
    "aws_s3_bucket_public_access_block": s3_sub("get-public-access-block"),
    "aws_s3_bucket_ownership_controls": s3_sub("get-bucket-ownership-controls"),
    "aws_s3_bucket_server_side_encryption_configuration": s3_sub(None),
    "aws_s3_bucket_versioning": s3_sub(None),
    "aws_s3_bucket_policy": s3_sub("get-bucket-policy"),
    "aws_s3_bucket_cors_configuration": s3_sub("get-bucket-cors"),
    "aws_s3_bucket_lifecycle_configuration": s3_sub("get-bucket-lifecycle-configuration"),
    "aws_cloudfront_origin_access_control": resolve_cloudfront_oac,
    "aws_cloudfront_function": resolve_cloudfront_function,
    "aws_cloudfront_vpc_origin": resolve_cloudfront_vpc_origin,
    "aws_cloudfront_distribution": resolve_cloudfront_distribution,
    "aws_wafv2_web_acl": resolve_wafv2_web_acl,
    "aws_wafv2_web_acl_logging_configuration": resolve_wafv2_logging,
    "aws_cloudwatch_log_group": resolve_log_group,
    "aws_cloudwatch_event_rule": resolve_event_rule,
    "aws_cloudwatch_event_target": resolve_event_target,
    "aws_acm_certificate": resolve_acm_certificate,
    "aws_route53_zone": resolve_route53_zone,
    "aws_route53_record": resolve_route53_record,
    "aws_cognito_user_pool": resolve_cognito_user_pool,
    "aws_cognito_user_pool_client": resolve_cognito_client,
    "aws_cognito_user_pool_domain": resolve_cognito_domain,
    "aws_cognito_managed_login_branding": resolve_cognito_branding,
    "aws_secretsmanager_secret": resolve_secret,
    "aws_secretsmanager_secret_version": resolve_secret_version,
    "aws_ssm_parameter": by_name("ssm", "get-parameter", "--name"),
    "aws_scheduler_schedule_group": by_name("scheduler", "get-schedule-group", "--name"),
    "aws_scheduler_schedule": resolve_schedule,
    "aws_lambda_function": by_name("lambda", "get-function", "--function-name", "function_name"),
    "aws_lambda_permission": resolve_lambda_permission,
    "aws_guardduty_malware_protection_plan": resolve_malware_protection_plan,
    "aws_backup_vault": by_name("backup", "describe-backup-vault", "--backup-vault-name"),
    "aws_backup_vault_lock_configuration": resolve_backup_vault_lock,
    "aws_backup_plan": resolve_backup_plan,
    "aws_backup_selection": resolve_backup_selection,
    "aws_sns_topic": resolve_sns_topic,
    "aws_sns_topic_policy": resolve_sns_topic_policy,
    "aws_chatbot_slack_channel_configuration": resolve_chatbot,
}


def render(imports: list[tuple[str, str]], skipped: list[tuple[str, str]]) -> str:
    lines = [
        "# scripts/terraform_import/generate_imports.py が書き出したファイル。",
        "# アカウント ID の入った ARN を含むので、コミットしない。import を apply したら消す",
        "",
    ]
    for address, import_id in imports:
        lines += ["import {", f"  to = {address}", f"  id = {json.dumps(import_id)}", "}", ""]
    if skipped:
        lines.append("# 取り込まないリソース（plan では「作る」と出る）")
        lines += [f"# - {address}: {reason}" for address, reason in skipped]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "plan", type=Path, help="terraform show -json で書き出した、空の state の plan"
    )
    parser.add_argument("-o", "--output", type=Path, required=True, help="書き出す .tf のファイル")
    args = parser.parse_args()

    plan = json.loads(args.plan.read_text())
    generator = Generator(plan)
    imports, skipped = generator.generate()
    args.output.write_text(render(imports, skipped))

    sys.stderr.write(f"import ブロック: {len(imports)} 件 → {args.output}\n")
    if skipped:
        sys.stderr.write(f"取り込まないリソース: {len(skipped)} 件\n")
        for address, reason in skipped:
            sys.stderr.write(f"  - {address}: {reason}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
