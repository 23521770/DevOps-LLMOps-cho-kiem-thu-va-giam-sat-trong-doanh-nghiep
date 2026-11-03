output "agent" {
  description = "CI agent ngoài cluster; IP public có thể đổi sau Stop/Start."
  value = {
    instance_id = aws_instance.agent.id
    private_ip  = aws_instance.agent.private_ip
    public_ip   = aws_instance.agent.public_ip
    ssh_user    = "ubuntu"
  }
}
