import aws_cdk
from aws_cdk import (
    Stack,
    aws_ecs as ecs,
    aws_ecr_assets as ecr_assets,
    aws_ec2 as ec2,
    aws_iam as iam,
    aws_ses as ses,
    aws_efs as efs,
    Duration,
    aws_elasticloadbalancingv2 as elbv2,
    aws_autoscaling as autoscaling,
)
from constructs import Construct


class Lab1Stack(Stack):
    API_SERVER_PORT = 8080 # Must match the one exposed in the Dockerfile
    MIN_TASK_COUNT = 3


    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        cfn_parameter = aws_cdk.CfnParameter(
            self,
            "SysAdminAddress"
        )

        # Account's default VPC
        vpc = ec2.Vpc.from_lookup(
            self,
            "vpc",
            is_default = True)

        ec2_instance_role = iam.Role(
            self,
            "Ec2InstanceRole",
            assumed_by=iam.ServicePrincipal("ec2.amazonaws.com"),
            managed_policies=[iam.ManagedPolicy.from_aws_managed_policy_name("service-role/AmazonEC2ContainerServiceforEC2Role")]
        )

        asg_sg = ec2.SecurityGroup(self, "AsgSg", vpc=vpc, allow_all_outbound=True)

        launch_template = ec2.LaunchTemplate(
            self,
            "LaunchTemplate",
            instance_type = ec2.InstanceType("t4g.small"),
            machine_image = ecs.EcsOptimizedImage.amazon_linux2(ecs.AmiHardwareType.ARM),
            role = ec2_instance_role,
            user_data = ec2.UserData.for_linux(),
            security_group = asg_sg,
        )

        # Create Auto Scaling group
        asg = autoscaling.AutoScalingGroup(
            self,
            "asg",
            vpc = vpc,
            launch_template = launch_template,
            min_capacity=self.MIN_TASK_COUNT,
            max_capacity=self.MIN_TASK_COUNT * 2,
            az_capacity_distribution_strategy=autoscaling.CapacityDistributionStrategy.BALANCED_ONLY)
             #launch_template xor mixed_instances_policy xor (instance_type + machine_image ).

        asg.scale_on_cpu_utilization("CpuScaling", target_utilization_percent=70)


        # Create ASG capacity provider for ECS
        capacity_provider = ecs.AsgCapacityProvider(
            self,
            "AsgCapacityProvider",
            auto_scaling_group=asg,
            enable_managed_termination_protection=False)

        # Create ECS cluster
        cluster = ecs.Cluster(self, "cluster", vpc=vpc)

        # Add capacity provider to cluster
        cluster.add_asg_capacity_provider(capacity_provider)

        # Here we are defining a Docker image with the contents of the specified directory.
        # CDK will build the image and push it to ECR automatically upon CDK deploy
        api_server_image_asset = ecr_assets.DockerImageAsset(
            self, 'ApiServerImageAsset',   #CDK internal id
            directory='assets/api_server',
            asset_name='ApiServerImageAsset', #ECR name (+hash for uniqueness)
            platform=ecr_assets.Platform.LINUX_ARM64
        )

        monitoring_image_asset = ecr_assets.DockerImageAsset(
            self,
            "MonitoringServerImageAsset",
            directory = "assets/monitoring",
            asset_name = "MonitoringServerImageAsset",
            platform = ecr_assets.Platform.LINUX_ARM64
        )

        # Below we define the ECS task role that grants containers in the task permission to call AWS APIs on your behalf,
        # and the execution role that grants the ECS agent permission to call AWS APIs on your behalf.
        task_role = iam.Role(
            self,
            "ApiServerTaskRole",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com") #determines who assumes the permissions defined in add_to_policy, ecs only in both role rypes
        ) #ECS is allowed to assume this task_role role on behalf of a task


        monitoring_task_role = iam.Role(
            self,
            "MonitoringTaskRole",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
        )

        # Scope SES to the verified sys admin identity only
        monitoring_task_role.add_to_policy(iam.PolicyStatement(
            actions=["ses:SendEmail"],
            resources=[f"arn:aws:ses:{self.region}:{self.account}:identity/{cfn_parameter.value_as_string}"],
        ))

        # Scope ECS list to this cluster only
        monitoring_task_role.add_to_policy(iam.PolicyStatement(
            actions=["ecs:ListContainerInstances"],
            resources=[cluster.cluster_arn],
        ))

        # Scope ECS describe to container instances under this cluster only
        monitoring_task_role.add_to_policy(iam.PolicyStatement(
            actions=["ecs:DescribeContainerInstances"],
            resources=[f"arn:aws:ecs:{self.region}:{self.account}:container-instance/{cluster.cluster_name}/*"],
        ))

        # GetMetricStatistics does not support resource-level permissions — must be "*"
        monitoring_task_role.add_to_policy(iam.PolicyStatement(
            actions=["cloudwatch:GetMetricStatistics"],
            resources=["*"],
        ))





        execution_role = iam.Role(
            self, "ExecutionRole",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AmazonECSTaskExecutionRolePolicy"
                )
            ],
        )



        task_role.add_to_policy(iam.PolicyStatement(
            actions=["iam:PassRole"],
            resources=[monitoring_task_role.role_arn, execution_role.role_arn],
        ))
        #handing off the monitoring and executing roles




        # Create the ECS task definition with the two roles defined above
        task_definition_API = ecs.TaskDefinition(
            self,
            "API_task",
            compatibility = ecs.Compatibility.EC2,
            task_role = task_role,
            execution_role = execution_role)

        task_definition_monitoring = ecs.TaskDefinition(
            self,
            "monitoring_task",
            compatibility = ecs.Compatibility.EC2,
            task_role=monitoring_task_role,
            execution_role = execution_role)


        # Add a container to the task definition using the image asset defined earlier
        container = task_definition_API.add_container(
            "task_container_api",
            image= ecs.ContainerImage.from_docker_image_asset(api_server_image_asset),
            environment = {
                "CLUSTER_NAME": cluster.cluster_name,
                "MONITORING_TASK_ARN": task_definition_monitoring.task_definition_arn,
                "AWS_DEFAULT_REGION": self.region},
            memory_limit_mib =512,
            logging=ecs.LogDrivers.aws_logs(stream_prefix="api-server")
            )


        task_role.add_to_policy(iam.PolicyStatement(
            actions=["ecs:RunTask"],
            resources=[task_definition_monitoring.task_definition_arn],
        ))


        container2 = task_definition_monitoring.add_container(
            "task_container_monitoring",
            image= ecs.ContainerImage.from_docker_image_asset(monitoring_image_asset),
            environment = {
                "CLUSTER_NAME": cluster.cluster_name,
                "SYS_ADMIN_EMAIL": cfn_parameter.value_as_string,
                "AWS_DEFAULT_REGION": self.region},
            memory_limit_mib =256, #maximum amount of RAM (in MiB, mebibytes) the container is allowed to use, only not needed for fargate
            logging=ecs.LogDrivers.aws_logs(stream_prefix="monitoring"),
            )

        # Here we define which ports the container exposes (those our app listens on)
        container.add_port_mappings(ecs.PortMapping(container_port=self.API_SERVER_PORT))

        # Here we create a security group for the ALB that will front the ECS service,
        # allowing inbound HTTP requests, and all outbound traffic.
        # We also allow the ALB to reach the ASG
        alb_sg = ec2.SecurityGroup(self, "AlbSg", vpc=vpc, allow_all_outbound=True)
        alb_sg.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(80))
        asg.connections.allow_from(alb_sg, ec2.Port.tcp(self.API_SERVER_PORT))

        asg.connections.allow_from(alb_sg, ec2.Port.tcp_range(32768, 65535))

        # Here we are creating the ALB that will front the ECS service,
        # along with a listener on HTTP port
        alb = elbv2.ApplicationLoadBalancer(
            self,
            "Alb",
            vpc=vpc,
            internet_facing=True,
            security_group=alb_sg,
            load_balancer_name='ApiServerServiceLB'
        )

        listener = alb.add_listener("Listener", port=80, open=False)

        # Create the ECS service
        service = ecs.Ec2Service(
            self,
            "ecs_service",
            task_definition = task_definition_API,
            cluster = cluster,
            desired_count = self.MIN_TASK_COUNT,
            health_check_grace_period=Duration.seconds(180),
            placement_strategies=[
                ecs.PlacementStrategy.spread_across("attribute:ecs.availability-zone"),
            ])

        scalable_target = service.auto_scale_task_count(
            min_capacity=self.MIN_TASK_COUNT,
            max_capacity=self.MIN_TASK_COUNT * 2,
        )
        scalable_target.scale_on_cpu_utilization(
            "ServiceCpuScaling",
            target_utilization_percent=70,
        )

        # Here we define the service as a target for the listener.
        listener.add_targets(
            "ServiceTarget",
            port=self.API_SERVER_PORT,
            targets=[service],
            health_check=elbv2.HealthCheck(
                path="/health",
                interval=Duration.seconds(30),
            ),
            deregistration_delay=Duration.seconds(30),
        )


        ses.CfnEmailIdentity(
            self,
            "SysAdminEmailIdentity",
            email_identity=cfn_parameter.value_as_string)




        efs_system = efs.FileSystem(
            self,
            "EFS",
            vpc = vpc,
            removal_policy = aws_cdk.RemovalPolicy.DESTROY #delete filesystem on cdk destroy so as to avoid accumulating orphaned filesystems, default is RETAIN
        )

        efs_system.connections.allow_default_port_from(asg)

        task_definition_API.add_volume(
            name="EFSVolume",
            efs_volume_configuration=ecs.EfsVolumeConfiguration(
                file_system_id=efs_system.file_system_id,
            ),
        )

        container.add_mount_points(ecs.MountPoint(
            container_path = "/data",
            source_volume = "EFSVolume",
            read_only=False
        ))


        aws_cdk.CfnOutput(
            self,
            "ALB_DNS",
            value=alb.load_balancer_dns_name)
