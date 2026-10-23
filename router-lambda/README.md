# Router proxy (AWS Lambda)

The hosted proxy behind `ProxyRouter` (`backend/privacy_layer/adapters/proxy_router.py`). It
holds the provider API key, so the local backend only ever has a proxy token. It only ever sees
masked text, and it never logs request or response bodies.

```
POST <function URL>
Authorization: Bearer <PROXY_TOKEN>
{"messages": [{"role": "system" | "user" | "assistant", "content": "..."}]}

200 {"content": "<reply>"}
400 malformed body · 401 bad token · 502 provider failed
```

The handler (`src/handler.py`) uses only the standard library, so deploying it requires no
packaging and no Docker. It calls any OpenAI-compatible Chat Completions API. To switch to
OpenRouter, set `OpenAIBaseUrl` to `https://openrouter.ai/api/v1`, use an OpenRouter key, and use
a model name such as `openai/gpt-4o-mini`.

Responses aren't streamed. The whole reply comes back at once (see PIPE-7 in
`docs/todos/pipeline.md`).

## Tests

From the repo root, using the backend venv:

```sh
backend/.venv/bin/pytest router-lambda/tests
```

## One-time AWS setup

1. **Account.** Create an AWS account and turn on MFA for the root user. In *Billing → Budgets*,
   create a monthly cost budget (e.g. $5) with an email alert. Lambda at this volume stays within
   the free tier, so the real cost is model usage. Set a monthly usage limit on your OpenAI
   account too.
2. **A deploy user.** Don't deploy as root. In *IAM → Users*, create a user, attach
   `AdministratorAccess` (fine for a solo student account), and under *Security credentials*
   create an access key for "Command Line Interface".
3. **Tools.**
   ```sh
   brew install awscli aws-sam-cli
   aws configure          # paste the access key + secret; region e.g. us-east-1; output json
   aws sts get-caller-identity   # should print your IAM user
   ```
4. **Secrets.** Get an API key from platform.openai.com, then generate a proxy token:
   ```sh
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
   Keep both in your password manager. Never commit them.

## Deploy

```sh
cd router-lambda
sam build
sam deploy --guided
```

The guided deploy asks:

| Prompt                                              | Answer                                    |
| --------------------------------------------------- | ----------------------------------------- |
| Stack Name                                          | `privacy-layer-router`                    |
| AWS Region                                          | the same region as `aws configure`        |
| Parameter ProxyToken / OpenAIApiKey                 | paste them (input is hidden)              |
| Parameter OpenAIModel / OpenAIBaseUrl               | Enter for the defaults                    |
| Confirm changes before deploy                       | `y`                                       |
| Allow SAM CLI IAM role creation                     | `y`                                       |
| RouterFunction Function Url has no authentication… | `y` (the handler checks the bearer token) |
| Save arguments to configuration file                | `y`                                       |

When it finishes, it prints the **FunctionUrl** output. `samconfig.toml` is gitignored, because
it may contain the parameter values.

Check the deployment:

```sh
URL=<FunctionUrl>
curl -s -X POST "$URL" -d '{"messages":[{"role":"user","content":"hi"}]}'           # 401
curl -s -X POST "$URL" -H "Authorization: Bearer $TOKEN" \
  -d '{"messages":[{"role":"user","content":"Say hi to [PERSON_1]."}]}'               # 200
```

Then point the backend at it in `backend/.env` (copied from `backend/.env.example`):

```sh
PRIVACY_LAYER_ROUTER=proxy
PRIVACY_LAYER_PROXY_URL=<FunctionUrl>
PRIVACY_LAYER_PROXY_TOKEN=<token>
```

## Day to day

```sh
sam build && sam deploy                                   # redeploy after editing the handler
sam deploy --parameter-overrides OpenAIModel=gpt-4o       # change a parameter (re-enter NoEcho ones if asked)
sam logs --stack-name privacy-layer-router --tail         # logs (status lines only, no bodies)
sam delete --stack-name privacy-layer-router              # tear it all down
```

If `curl` gets `403 Forbidden` (not 401), the function URL's public-invoke permission is
missing. Update the SAM CLI (`brew upgrade aws-sam-cli`) and redeploy.

To rotate the token, redeploy with a new `ProxyToken` and update `PRIVACY_LAYER_PROXY_TOKEN`.
