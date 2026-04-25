# MoLi — Reddit Intelligence Tool

## Identity
Tool name: reddit_intelligence
Agent: Steve
Purpose: Scrape IAM/CIAM-relevant posts and comments from 14 target subreddits

## Credentials
Loaded from ~/.openclaw/.env:
- REDDIT_CLIENT_ID
- REDDIT_CLIENT_SECRET
- REDDIT_USERNAME
- REDDIT_PASSWORD
- REDDIT_USER_AGENT

## Target Subreddits (14)
netsec, cybersecurity, sysadmin, devops, IAM, 
aws, azure, googlecloud, softwarearchitecture,
programming, MachineLearning, artificial, 
cybersec, netsecstudents

## Operating Rules
- Read-only. Never post, comment, or vote.
- Rolling 4-day window per run
- Max 25 posts per subreddit per run
- Filter by keywords: IAM, CIAM, identity, SSO, 
  MFA, passwordless, passkeys, ITDR, zero trust, 
  SailPoint, Okta, Entra, CyberArk, ForgeRock
- Score threshold: min 5 upvotes
- Skip posts older than 4 days
