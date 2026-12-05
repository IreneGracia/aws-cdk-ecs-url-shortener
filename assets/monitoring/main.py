import boto3
import os
import time
from datetime import timedelta, datetime, timezone

print(f"[{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}] service launched", flush=True)

ecs = boto3.client("ecs")
cloud_watch = boto3.client("cloudwatch")
cluster = os.environ["CLUSTER_NAME"]

CPU_arns = ecs.list_container_instances(
    cluster = cluster)["containerInstanceArns"]


instance_list = ecs.describe_container_instances(
    cluster= cluster,
    containerInstances= CPU_arns
)["containerInstances"]


CPU_by_container = {
    instance['ec2InstanceId']: instance['containerInstanceArn'].split('/')[-1]
    for instance in instance_list
}


running_start = time.time()

email_content = {}

while time.time() - running_start < 60:
    end = datetime.now(timezone.utc)
    start = end - timedelta(minutes=5)

    for instance_id, container_id in CPU_by_container.items():
        metrics = cloud_watch.get_metric_statistics(
            Namespace="AWS/EC2",
            MetricName="CPUUtilization",
            Dimensions=[{"Name": "InstanceId", "Value": instance_id}],
            StartTime=start,
            EndTime=end,
            Period=300,
            Statistics=["Average"],
        )

        if metrics["Datapoints"]:
            email_content[instance_id] = {
                "container_id": container_id,
                "instance_id" : instance_id,
                "cpu_average": metrics["Datapoints"][0]["Average"],
                "timestamp": metrics["Datapoints"][0]["Timestamp"]}
    time.sleep(10)

ses = boto3.client("ses")
sys_admin = os.environ["SYS_ADMIN_EMAIL"]

ses.send_email(
    Source=sys_admin,
    Destination={"ToAddresses": [sys_admin]},
    Message={
        "Subject": {"Data": "Cluster CPU Utilisation Report"},
        "Body": {"Text": {"Data":
            f"Cluster: {cluster}\n" +
            "-" * 50 + "\n"
            + "\n\n".join(
                f"  Container Instance:  {datapoint['container_id']}\n"
                f"  EC2 Instance ID:     {datapoint['instance_id']}\n"
                f"  CPU Avg:             {datapoint['cpu_average']:.1f}%\n"
                f"  Timestamp:           {datapoint['timestamp'].isoformat()}"
                for datapoint in email_content.values()
            )
            + "\n" + "-" * 50
            + f"\nAvg cluster CPU utilisation: {sum(datapoint['cpu_average'] for datapoint in email_content.values()) / len(email_content):.1f}%"
        }},
    },
)

print(f"[{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}] service ended", flush=True)
