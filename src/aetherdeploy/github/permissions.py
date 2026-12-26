"""What each environment may do in AWS, as IAM policies.

A role only reaches what carries the name or the tags of its own environment.
Where AWS decides the identifier, as in networks, the templates tag everything
they create with ``Project`` and ``Environment``, and the policy demands it.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

# environment → the account it lives in
ACCOUNT_OF = {"feature": "test", "integration": "test", "release": "prod", "hotfix": "prod", "prod": "prod"}
WITH_PLAN = ("release", "hotfix", "prod")

_DESCRIBE = [
    "application-autoscaling:Describe*", "application-autoscaling:ListTagsForResource",
    "cloudfront:Get*", "cloudfront:List*", "cloudwatch:DescribeAlarms", "ec2:Describe*", "ec2:GetManagedPrefixListEntries",
    "ecs:Describe*", "ecs:List*", "elasticache:Describe*", "elasticache:ListTagsForResource",
    "elasticloadbalancing:Describe*", "logs:DescribeLogGroups", "logs:ListTagsForResource",
    "rds:Describe*", "rds:ListTagsForResource", "servicequotas:Get*", "servicequotas:List*",
    "sts:GetCallerIdentity", "wafv2:Get*", "wafv2:List*",
]
_TAGGED = ["ec2:*", "elasticloadbalancing:*", "cloudfront:*", "application-autoscaling:*"]
# Not "Create*": it includes ec2:CreateTags, which could claim what belongs to another environment.
_CREATE_TAGGED = [
    "application-autoscaling:RegisterScalableTarget",
    "cloudfront:CreateVpcOrigin",
    "ec2:AllocateAddress", "ec2:CreateInternetGateway", "ec2:CreateNatGateway", "ec2:CreateRouteTable",
    "ec2:CreateSecurityGroup", "ec2:CreateSubnet", "ec2:CreateVpc",
    "elasticloadbalancing:CreateListener", "elasticloadbalancing:CreateLoadBalancer", "elasticloadbalancing:CreateTargetGroup",
]
_LINKED = ["ecs", "elasticloadbalancing", "rds", "elasticache", "ecs.application-autoscaling", "vpcorigin.cloudfront"]


def role_prefix(slug: str) -> str:
    """``aetherdeploy-<project>``, short enough for the 64 characters of a role."""
    if len(slug) > 32:
        slug = f"{slug[:27].rstrip('-')}-{hashlib.sha256(slug.encode()).hexdigest()[:4]}"
    return f"aetherdeploy-{slug}"


def boundary_arn(slug: str, env: str, account: str) -> str:
    """The most that the application of ``env`` may do."""
    return f"arn:aws:iam::{account}:policy/{role_prefix(slug)}-{env}-app"


@dataclass(frozen=True)
class Scope:
    """Where one environment of a project lives. Names may have ``*``."""

    env: str
    slug: str       # the project, as in the store of the state and in the images
    project: str    # the project, as in the names of what is created
    label: str      # the environment, as in its tags and its folder of the state
    account: str
    region: str
    bucket: str
    boundary: str   # ARN of the most the application itself may do
    prod_name: str  # what release and hotfix copy

    @property
    def name(self) -> str:
        """What every resource of the environment is called."""
        return f"{self.project}-{self.label}"

    @property
    def secrets(self) -> str:
        return self.arn("secretsmanager", f"secret:{self.project}/{self.label}/*")

    @property
    def alarms(self) -> list[str]:
        # Those of CloudFront are always in us-east-1.
        regions = sorted({self.region, "us-east-1"})
        return [f"arn:aws:cloudwatch::{self.account}:dashboard/{self.name}",
                *(f"arn:aws:cloudwatch:{r}:{self.account}:alarm:{self.name}-*" for r in regions),
                *(f"arn:aws:sns:{r}:{self.account}:{self.name}-alerts" for r in regions)]

    def arn(self, service: str, resource: str, region: bool = True) -> str:
        return f"arn:aws:{service}:{self.region if region else ''}:{self.account}:{resource}"

    def store(self, *keys: str) -> list[str]:
        return [f"arn:aws:s3:::{self.bucket}/{key}" for key in keys]


def _allow(sid: str, actions: list[str] | str, resources: list[str] | str, condition: dict | None = None) -> dict:
    statement = {"Sid": sid, "Effect": "Allow", "Action": actions, "Resource": resources}
    return {**statement, "Condition": condition} if condition else statement


def _policy(*statements: dict | None) -> dict:
    return {"Version": "2012-10-17", "Statement": [s for s in statements if s]}


def _reading(at: Scope) -> list[dict]:
    """What Terraform and AetherDeploy read, whatever they do next."""
    return [
        _allow("Describe", _DESCRIBE, "*"),
        _allow("ReadOwn", [
            "iam:GetRole", "iam:GetRolePolicy", "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole",
            "iam:ListRolePolicies", "secretsmanager:DescribeSecret", "secretsmanager:GetResourcePolicy",
            "secretsmanager:GetSecretValue", "sqs:GetQueueAttributes", "sqs:GetQueueUrl", "sqs:ListQueueTags",
        ], [at.arn("iam", f"role/{at.name}-*", region=False), at.secrets, at.arn("sqs", f"{at.name}*")]),
        _allow("ReadSite", ["s3:GetBucket*", "s3:Get*Configuration", "s3:ListBucket"], f"arn:aws:s3:::{at.name}-site-{at.account}"),
        _allow("ReadAlarms", ["cloudwatch:GetDashboard", "cloudwatch:ListTagsForResource", "sns:GetSubscriptionAttributes",
                              "sns:GetTopicAttributes", "sns:ListTagsForResource"],
               at.alarms) if at.env in WITH_PLAN else None,
        _allow("ReadStore", ["s3:GetBucketPublicAccessBlock", "s3:GetBucketVersioning", "s3:GetEncryptionConfiguration",
                             "s3:ListBucket"], f"arn:aws:s3:::{at.bucket}"),
        _allow("ReadRecords", "s3:GetObject", at.store(f"{at.label}/*", f"plans/{at.env}/*", "releases/*", "sites/*")),
        _allow("Lock", ["s3:DeleteObject", "s3:PutObject"], at.store(f"{at.label}/terraform.tfstate.tflock")),
    ]


def _images(at: Scope) -> list[dict]:
    return [
        _allow("ImageLogin", "ecr:GetAuthorizationToken", "*"),
        _allow("PushImage", [
            "ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload", "ecr:DescribeRepositories",
            "ecr:GetDownloadUrlForLayer", "ecr:InitiateLayerUpload", "ecr:PutImage", "ecr:UploadLayerPart",
        ], at.arn("ecr", f"repository/{at.slug}/{at.env}")),
    ]


def _reading_images(at: Scope) -> list[dict]:
    """To check again, before publishing it, the image that release or hotfix validated."""
    return [
        _allow("ImageLogin", "ecr:GetAuthorizationToken", "*"),
        _allow("ReadImage", ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"],
               [at.arn("ecr", f"repository/{at.slug}/{env}") for env in ("release", "hotfix")]),
    ]


def plan_policy(at: Scope) -> dict:
    """Calculates a plan and keeps it. It cannot change the environment."""
    builds = at.env != "prod"  # prod receives what release or hotfix built
    return _policy(
        *_reading(at),
        _allow("KeepPlan", "s3:PutObject", at.store(f"plans/{at.env}/*", *(["sites/*"] if builds else []))),
        *(_images(at) if builds else _reading_images(at)),
    )


def deploy_policy(at: Scope) -> dict:
    """Creates, changes and destroys its environment, and no other."""
    tags = {"Project": at.project, "Environment": at.label}
    own = {"StringLike": {f"aws:ResourceTag/{key}": value for key, value in tags.items()}}
    new = {"StringLike": {f"aws:RequestTag/{key}": value for key, value in tags.items()}}
    unowned = {"Null": {"aws:ResourceTag/Environment": "true"}}
    creating = {"Null": {"ec2:CreateAction": "false"}}
    records = {
        "release": ["releases/validated/*", "releases/code/*"],
        "hotfix": ["releases/validated/*", "releases/code/*"],
        "prod": ["releases/published/*", "releases/prod.json"],
    }.get(at.env)
    return _policy(
        *_reading(at),
        _allow("State", ["s3:DeleteObject", "s3:PutObject"], at.store(f"{at.label}/*")),
        _allow("Records", "s3:PutObject", at.store(*records)) if records else None,
        *(_images(at) if at.env not in WITH_PLAN else []),
        _allow("CreateTagged", _CREATE_TAGGED, "*", new),
        _allow("TagWhileCreating", "ec2:CreateTags", "*", {**new, **creating}),
        _allow("TagUnowned", ["application-autoscaling:TagResource", "cloudfront:TagResource", "elasticloadbalancing:AddTags"],
               "*", {**new, **unowned}),
        _allow("ManageTagged", _TAGGED, "*", own),
        # AWS accepts no name nor tag for these. It refuses to delete an access control in use, and
        # SetWebACL does nothing without the permission of "Firewall" on the same balancer.
        _allow("Untagged", ["cloudfront:CreateDistribution", "cloudfront:CreateOriginAccessControl",
                            "cloudfront:DeleteOriginAccessControl", "elasticloadbalancing:SetWebACL"], "*"),
        *([
            _allow("Alarms", ["cloudwatch:DeleteAlarms", "cloudwatch:DeleteDashboards", "cloudwatch:PutDashboard", "cloudwatch:PutMetricAlarm",
                              "cloudwatch:TagResource", "cloudwatch:UntagResource", "sns:CreateTopic", "sns:DeleteTopic",
                              "sns:SetTopicAttributes", "sns:Subscribe", "sns:TagResource", "sns:Unsubscribe", "sns:UntagResource"], at.alarms),
        ] if at.env in WITH_PLAN else []),
        _allow("FirewallRules", ["ec2:AuthorizeSecurityGroup*", "ec2:RevokeSecurityGroup*"], at.arn("ec2", "security-group-rule/*")),
        _allow("ManageNamed", ["ecs:*", "elasticache:*", "logs:*", "rds:*", "s3:*", "secretsmanager:*", "sqs:*", "wafv2:*"], [
            at.arn("ecs", f"cluster/{at.name}"), at.arn("ecs", f"service/{at.name}/*"), at.arn("ecs", f"task-definition/{at.name}:*"),
            at.arn("elasticache", f"cluster:{at.name}*"), at.arn("elasticache", f"replicationgroup:{at.name}"),
            at.arn("elasticache", f"subnetgroup:{at.name}"), at.arn("logs", f"log-group:/ecs/{at.name}*"),
            at.arn("rds", f"cluster:{at.name}"), at.arn("rds", f"cluster-snapshot:{at.name}-final-*"),
            at.arn("rds", f"db:{at.name}-*"), at.arn("rds", f"subgrp:{at.name}"),
            f"arn:aws:s3:::{at.name}-site-{at.account}", f"arn:aws:s3:::{at.name}-site-{at.account}/*",
            at.secrets, at.arn("sqs", f"{at.name}*"), at.arn("wafv2", f"regional/webacl/{at.name}/*"),
        ]),
        # AWS asks for permission on these too, and they belong to nobody.
        _allow("SharedParts", ["elasticache:Create*", "elasticache:Modify*", "rds:CreateDB*", "rds:ModifyDB*",
                               "rds:RestoreDBClusterToPointInTime", "wafv2:CreateWebACL", "wafv2:UpdateWebACL"],
               [at.arn("elasticache", "parametergroup:default.*"), at.arn("rds", "cluster-pg:default.*"), at.arn("rds", "og:default:*"),
                at.arn("rds", "pg:default.*"), at.arn("wafv2", "regional/managedruleset/*")]),
        _allow("Firewall", ["wafv2:AssociateWebACL", "wafv2:DisassociateWebACL"],
               at.arn("elasticloadbalancing", f"loadbalancer/app/{at.name}/*")),
        # AWS accepts no name here. What is running keeps running: the definition only stops being offered.
        _allow("OldDefinitions", "ecs:DeregisterTaskDefinition", "*"),
        _allow("CopyProd", "rds:RestoreDBClusterToPointInTime", at.arn("rds", f"cluster:{at.prod_name}"))
        if at.env in ("release", "hotfix") else None,
        # A role made here can do no more than the boundary, whatever it is given.
        _allow("Roles", ["iam:AttachRolePolicy", "iam:CreateRole", "iam:DeleteRolePolicy", "iam:DetachRolePolicy", "iam:PutRolePermissionsBoundary",
                         "iam:PutRolePolicy"],
               at.arn("iam", f"role/{at.name}-*", region=False), {"StringEquals": {"iam:PermissionsBoundary": at.boundary}}),
        _allow("OwnRoles", ["iam:DeleteRole", "iam:TagRole", "iam:UntagRole"], at.arn("iam", f"role/{at.name}-*", region=False)),
        _allow("PassRole", "iam:PassRole", at.arn("iam", f"role/{at.name}-*", region=False),
               {"StringEquals": {"iam:PassedToService": "ecs-tasks.amazonaws.com"}}),
        _allow("LinkedRoles", "iam:CreateServiceLinkedRole", "*",
               {"StringEquals": {"iam:AWSServiceName": [f"{name}.amazonaws.com" for name in _LINKED]}}),
    )


def boundary_policy(at: Scope) -> dict:
    """The most that the application, or whoever controls it, may do."""
    return _policy(
        _allow("ImageLogin", "ecr:GetAuthorizationToken", "*"),
        _allow("PullImage", ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"],
               at.arn("ecr", f"repository/{at.slug}/*")),
        _allow("Logs", ["logs:CreateLogStream", "logs:PutLogEvents"], at.arn("logs", f"log-group:/ecs/{at.name}*")),
        _allow("Secrets", "secretsmanager:GetSecretValue", at.secrets),
        _allow("Queue", ["sqs:ChangeMessageVisibility", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:GetQueueUrl",
                         "sqs:ReceiveMessage", "sqs:SendMessage"], at.arn("sqs", f"{at.name}*")),
    )
