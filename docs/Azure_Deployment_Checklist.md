# Azure deployment checklist

No Azure resources have been created. Confirm subscription eligibility, region and estimated costs before provisioning. The app requires a publicly reachable HTTPS ingress for the demo and a private or restricted database connection.

## Target services

- Azure Container Apps hosts the Docker image on port 8000. Configure external HTTPS ingress and an HTTP scaling rule. Set a minimum replica count appropriate for the demo and check costs.
- Azure Database for PostgreSQL Flexible Server stores incidents and staff accounts. Use TLS, restricted network access and a least-privilege application account.
- Azure Container Registry can hold the image. Registry and monitoring may incur charges.
- Azure Cost Management provides a budget alert. A budget alert does not automatically stop resources.

## Before deployment

1. Sign in to the intended Azure subscription and select a region. Use the Azure Pricing Calculator for 100 and 10,000 users, documenting request rate, storage and runtime assumptions.
2. Create a resource group. Provision PostgreSQL Flexible Server and confirm automated backup retention. Microsoft documents a default of seven days. Confirm the actual setting in the portal and test point-in-time restore to a separate server.
3. Build the image from the project root with Docker. Push it to the chosen registry using an authorized identity. Configure Container Apps to pull the image securely.
4. Configure application secrets in Container Apps. Set APP_ENV=production, DATABASE_URL to a TLS PostgreSQL URL using the psycopg driver, and SESSION_SECRET to a unique random value of at least 32 characters. Keep secrets out of source control.
5. Provision a camp and staff accounts using python -m backend.provision from a trusted environment with database access. Do not run the demo seed against the deployed database.
6. Enable HTTPS ingress and a scaling rule. Configure shared rate limiting at the ingress or gateway and verify trusted proxy settings. The application rate limiter is per process.
7. Configure a budget alert and inspect usage in Azure Monitor and Cost Management. Record screenshots without secrets.
8. Run the full workflow over HTTPS, test access restrictions and record results. Verify restore in a separate server. Review retention, logging, account management and data privacy before any real-world use.
9. After the course demonstration, review and remove unused resources to avoid charges. Check for retained backups, registry images and monitoring resources.

## References

https://learn.microsoft.com/en-us/azure/postgresql/backup-restore/concepts-backup-restore

https://learn.microsoft.com/en-us/azure/container-apps/scale-app

https://azure.microsoft.com/en-us/pricing/calculator/

