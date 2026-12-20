"""Taxonomy v0 rules, regex prefilter trie, and category next steps."""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    category: str
    weight: int
    pattern: str
    signal: str
    flags: int = re.IGNORECASE

    def compile(self) -> re.Pattern[str]:
        return re.compile(self.pattern, self.flags)


RULES: tuple[Rule, ...] = (
    Rule(
        "permissions",
        9,
        r"resource not accessible by integration",
        "integration token cannot access the resource",
    ),
    Rule(
        "permissions",
        8,
        r"remote:\s*permission to .+ denied",
        "remote rejected the push for this token",
    ),
    Rule(
        "permissions",
        7,
        r"requested url returned error:\s*403",
        "remote returned HTTP 403",
    ),
    Rule(
        "permissions",
        7,
        r"does not have permission",
        "actor does not have permission",
    ),
    Rule(
        "permissions",
        7,
        r"not granted .*(?:permission|contents:|pull-requests:|issues:|id-token:)",
        "workflow permissions block the job",
    ),
    Rule("permissions", 6, r"\bhttp(?:error)?\b.*\b403\b", "HTTP 403"),
    Rule("permissions", 6, r"insufficient permissions", "insufficient permissions"),
    Rule(
        "permissions",
        8,
        r"unauthorized: authentication required|pull access denied|requested access to the resource is denied",
        "registry authentication was denied",
    ),
    Rule(
        "permissions",
        8,
        r"\bbad credentials\b",
        "GitHub rejected the credentials",
    ),
    Rule(
        "permissions",
        8,
        r"security token included in the request is invalid",
        "cloud token was rejected",
    ),
    Rule(
        "permissions",
        8,
        r"401 \(unauthorized\)|credential provider could not acquire credentials|401 invalid token",
        "package feed or coverage token was rejected",
    ),
    Rule(
        "permissions",
        8,
        r"com\.apple\.quarantine.*(?:operation not permitted|denied|blocked|cannot be opened)|quarantine.*operation not permitted",
        "downloaded tool is quarantined",
    ),
    Rule(
        "permissions",
        8,
        r"not authorized to perform|accessdeniedexception",
        "cloud API denied the action",
    ),
    Rule(
        "permissions",
        8,
        r"artifactory returned 403",
        "artifact repository returned 403",
    ),
    Rule(
        "permissions",
        8,
        r"run again with the --allow-(?:net|read|write|env|run|ffi)",
        "Deno denied a runtime permission",
    ),
    Rule(
        "permissions",
        8,
        r"access to model \S+ is restricted|not in the authorized list",
        "model access was denied",
    ),
    Rule(
        "permissions",
        8,
        r"mongoservererror: authentication failed",
        "MongoDB rejected the credentials",
    ),
    Rule(
        "permissions",
        8,
        r"(?:not authorized|unauthorized|401|403).+sonar\.token|sonar\.token.+(?:invalid|rejected|unauthorized|denied|missing)",
        "Sonar scanner token was rejected",
    ),
    Rule(
        "permissions",
        8,
        r"provenance attestation is required",
        "publish requires provenance",
    ),
    Rule(
        "permissions",
        8,
        r"npm\.pkg\.github\.com.*(?:401|403|forbidden|unauthorized|denied)|(?:failed to publish|403|401).+npm\.pkg\.github\.com",
        "GitHub Packages rejected the publish",
    ),
    Rule(
        "permissions",
        8,
        r"remote cache unauthorized|nx cloud: unauthorized",
        "remote cache rejected the token",
    ),
    Rule(
        "permissions",
        8,
        r"not authorized to deploy workers",
        "Workers deploy was not authorized",
    ),
    Rule(
        "permissions",
        8,
        r"netlify authentication failed",
        "Netlify authentication failed",
    ),
    Rule(
        "permissions",
        8,
        r"exceeded its LFS budget",
        "Git LFS budget was exceeded",
    ),
    Rule(
        "permissions",
        8,
        r"failed to authorize:",
        "image pull was not authorized",
    ),
    Rule(
        "permissions",
        8,
        r"device unauthorized|unable to authenticate \(401\)",
        "device or Apple service rejected the identity",
    ),
    Rule(
        "permissions",
        8,
        r"\bis forbidden:|cannot (?:get|list|watch|create|update|patch|delete) resource",
        "cluster RBAC denied the call",
    ),
    Rule(
        "permissions",
        5,
        r"refusing to (?:force-push|allow)",
        "token refused a force-push or broader grant",
    ),
    Rule(
        "env",
        9,
        r"required environment variable .+ is not set",
        "required environment variable is unset",
    ),
    Rule(
        "env",
        8,
        r"environment variable .+ (?:is )?(?:not set|unset|missing|undefined)",
        "environment variable missing",
    ),
    Rule(
        "env",
        8,
        r"input required and not supplied",
        "action input was not supplied",
    ),
    Rule(
        "env",
        7,
        r"\b[A-Z][A-Z0-9_]{2,} is empty\b",
        "named variable is empty",
        flags=0,
    ),
    Rule(
        "env",
        6,
        r"secret .+ (?:not found|was not provided|is not set|is required, but not provided)",
        "secret was not provided",
    ),
    Rule(
        "env",
        8,
        r"missing required environment variable \S+",
        "required environment variable is unset",
    ),
    Rule(
        "env",
        8,
        r"no valid credential sources",
        "cloud credentials were not configured",
    ),
    Rule(
        "env",
        8,
        r"could not load the default credentials",
        "cloud credentials were not configured",
    ),
    Rule(
        "env",
        8,
        r"NO_PUBKEY\b",
        "package index signing key is missing",
    ),
    Rule(
        "env",
        8,
        r"require a PHP version",
        "PHP platform version does not match Composer",
    ),
    Rule(
        "env",
        8,
        r"supported Python range .+ is not compatible with the Python version|required Python version .+ does not match the Python version",
        "project Python range does not match the runner",
    ),
    Rule(
        "env",
        8,
        r"(?:##\[error\]|error:\s*)no files were found with the provided path:|artifact not found for name:",
        "artifact path or name matched nothing",
    ),
    Rule(
        "env",
        8,
        r"no signing certificate|no profiles for",
        "Apple signing material is missing",
    ),
    Rule(
        "env",
        8,
        r"provisioning profile .+ expired",
        "provisioning profile is expired",
    ),
    Rule(
        "env",
        8,
        r"could not read Username for",
        "non-interactive git clone had no username",
    ),
    Rule(
        "env",
        8,
        r"could not decrypt the repo",
        "match repo could not be decrypted",
    ),
    Rule(
        "env",
        8,
        r"keystore file .+ not found for signing config",
        "Android keystore is missing",
    ),
    Rule(
        "env",
        8,
        r"UnsupportedClassVersionError",
        "Java runtime is older than the tool",
    ),
    Rule(
        "env",
        8,
        r"Android SDK location not found",
        "Android SDK location is not set",
    ),
    Rule(
        "env",
        8,
        r"smudge filter lfs failed|git-lfs filter-process' failed",
        "git-lfs smudge filter failed",
    ),
    Rule(
        "env",
        8,
        r"deriveddata.{0,80}(?:does not exist|is not writable|no such file)",
        "Xcode DerivedData is missing",
    ),
    Rule(
        "env",
        8,
        r"codecov token is missing|not valid tokenless",
        "coverage upload token is missing",
    ),
    Rule(
        "env",
        8,
        r"sparse-checkout.*(?:not present|cannot|fatal|error|does not exist|missing)|fatal:\s*sparse-checkout",
        "sparse checkout missed a path",
    ),
    Rule(
        "env",
        8,
        r"packagemanager field.+(?:but corepack|does not match|mismatch|incompatible|expected)|corepack.+packagemanager field",
        "packageManager field does not match the tool",
    ),
    Rule(
        "env",
        8,
        r"android gradle plugin.+not compatible|minimum supported gradle version is",
        "Android Gradle plugin does not match Gradle",
    ),
    Rule(
        "env",
        8,
        r"vault password file .+ was not found|no vault secrets found",
        "Ansible vault password was not provided",
    ),
    Rule(
        "env",
        8,
        r"no url found for submodule|submodule not initialized",
        "git submodule was not initialized",
    ),
    Rule(
        "env",
        8,
        r"(?:auth token is required|please set|missing|unset|not set).{0,60}sentry_auth_token|sentry_auth_token.{0,40}(?:missing|unset|not set|required|empty)",
        "Sentry auth token is missing",
    ),
    Rule(
        "env",
        8,
        r"repo token was not provided",
        "coverage repo token was not provided",
    ),
    Rule(
        "env",
        8,
        r"dd_api_key is not set",
        "Datadog API key is missing",
    ),
    Rule(
        "env",
        8,
        r"new_relic_license_key was not provided",
        "New Relic license key is missing",
    ),
    Rule(
        "env",
        8,
        r"not logged in to pulumi|please run pulumi login",
        "Pulumi is not logged in",
    ),
    Rule(
        "env",
        8,
        r"please login with vercel login|(?:no token found|set|missing|unset).{0,40}vercel_token|vercel_token.{0,40}(?:missing|unset|not set|required|empty)",
        "Vercel token is missing",
    ),
    Rule(
        "env",
        8,
        r"incoming webhook returned 404|\bno_service\b",
        "Slack webhook URL was not found",
    ),
    Rule(
        "env",
        8,
        r"dirty database version",
        "database migration is dirty",
    ),
    Rule(
        "env",
        8,
        r"drift detected: your database schema is not in sync",
        "database schema drifted from migrations",
    ),
    Rule(
        "env",
        8,
        r"(?:missing project token|set|missing|unset).{0,40}chromatic_project_token|chromatic_project_token.{0,40}(?:missing|unset|not set|empty)|percy_token is missing",
        "visual snapshot token is missing",
    ),
    Rule(
        "env",
        8,
        r"not compatible with your version of node|unsupported engine|the engine \"node\" is incompatible",
        "Node engine does not match this runner",
    ),
    Rule(
        "env",
        8,
        r"with architecture \S+ was not found|unable to find node version",
        "requested runtime version is not on the runner",
    ),
    Rule(
        "env",
        8,
        r"can't find 'action\.ya?ml'|unable to resolve action .+ unable to find version",
        "composite action path or ref was not found",
    ),
    Rule("deps", 9, r"\bERESOLVE\b", "ERESOLVE"),
    Rule(
        "deps",
        8,
        r"unable to resolve dependency tree",
        "dependency tree could not be resolved",
    ),
    Rule("deps", 8, r"conflicting peer dependency", "conflicting peer dependency"),
    Rule(
        "deps",
        8,
        r"could not resolve dependency",
        "dependency could not be resolved",
    ),
    Rule(
        "deps",
        9,
        r"package\.json and package-lock\.json.+(?:in sync|out of sync|mismatch|update your lock)",
        "package.json and lockfile disagree",
    ),
    Rule(
        "deps",
        8,
        r"missing: .+ from lock file",
        "package missing from the lockfile",
    ),
    Rule("deps", 5, r"peer dep", "peer dependency conflict"),
    Rule(
        "deps",
        9,
        r"err_pnpm_outdated_lockfile|pnpm-lock\.yaml.+(?:out of date|outdated|not up to date)",
        "pnpm lockfile is out of date",
    ),
    Rule(
        "deps",
        8,
        r"ERR_PNPM_TARBALL_INTEGRITY",
        "pnpm tarball integrity check failed",
    ),
    Rule(
        "deps",
        8,
        r"not consistent with the packages selected in the dependency lock file|no package for registry\.terraform\.io",
        "Terraform provider lock is inconsistent",
    ),
    Rule(
        "deps",
        8,
        r"executable doesn't exist at .+/ms-playwright/|please run npx playwright install",
        "Playwright browser is not installed",
    ),
    Rule(
        "deps",
        8,
        r"could not find a version that satisfies",
        "pip could not satisfy a version",
    ),
    Rule(
        "deps",
        8,
        r"yarn\.lock.+(?:out of date|needs to be updated)",
        "yarn lockfile is out of date",
    ),
    Rule(
        "deps",
        8,
        r"poetry\.lock.+(?:out of date|not consistent)|since poetry\.lock was last generated",
        "poetry lockfile is out of date",
    ),
    Rule(
        "deps",
        8,
        r"uv\.lock needs to be updated",
        "uv lockfile needs an update",
    ),
    Rule(
        "deps",
        8,
        r"could not resolve all (?:files|artifacts|dependencies) for configuration",
        "Gradle could not resolve a configuration",
    ),
    Rule(
        "deps",
        8,
        r"updated gemfile\.lock to version control|bundler could not find compatible versions|gemfile\.lock.+(?:out of date|does not match)",
        "Bundler lockfile is out of date",
    ),
    Rule(
        "deps",
        8,
        r"missing go\.sum entry|verifying module: checksum mismatch",
        "go.sum entry is missing or mismatched",
    ),
    Rule(
        "deps",
        8,
        r"cargo\.lock needs to be updated|failed to select a version for the requirement",
        "Cargo lockfile could not select a version",
    ),
    Rule(
        "deps",
        8,
        r"\bis yanked\b",
        "crate version is yanked",
    ),
    Rule(
        "deps",
        8,
        r"has been yanked",
        "package version was yanked",
    ),
    Rule(
        "deps",
        8,
        r"go\.sum database checksum mismatch|sumdb checksum mismatch",
        "sumdb checksum does not match",
    ),
    Rule(
        "deps",
        8,
        r"distribution zip checksum does not match|could not validate the maven wrapper jar checksum",
        "build tool wrapper checksum does not match",
    ),
    Rule(
        "deps",
        8,
        r"solvepackagenotfound|packagesnotfounderror",
        "conda solver could not find a package",
    ),
    Rule(
        "deps",
        8,
        r"was unpublished from github packages",
        "package version was unpublished",
    ),
    Rule(
        "deps",
        8,
        r"could not resolve dependencies for project",
        "Maven could not resolve project dependencies",
    ),
    Rule(
        "deps",
        8,
        r"could not resolve package dependencies",
        "Swift package dependencies could not be resolved",
    ),
    Rule(
        "deps",
        8,
        r"could not find compatible versions for pod",
        "CocoaPods could not satisfy a pod",
    ),
    Rule(
        "deps",
        8,
        r"\bNU1102\b|unable to find package \S+ with version",
        "NuGet could not find a package",
    ),
    Rule(
        "deps",
        8,
        r"error: the lockfile is out of date",
        "Deno lockfile is out of date",
    ),
    Rule(
        "deps",
        8,
        r"does not provide attribute",
        "Nix flake output is missing",
    ),
    Rule(
        "deps",
        8,
        r"lockfile would have been modified by this install, which is explicitly forbidden",
        "Yarn refused to change a frozen lockfile",
    ),
    Rule(
        "deps",
        8,
        r"doesn't seem to be part of the project declared in .+\.pnp\.cjs",
        "Yarn PnP root does not match the install",
    ),
    Rule(
        "deps",
        8,
        r"do not match the hashes from the requirements file",
        "pip requirements hash does not match",
    ),
    Rule(
        "deps",
        8,
        r"coursier\.ResolutionException",
        "Coursier could not resolve a module",
    ),
    Rule(
        "deps",
        8,
        r"version solving failed",
        "pub could not solve a version",
    ),
    Rule(
        "deps",
        8,
        r"lockfile had changes, but lockfile is frozen",
        "Bun lockfile is frozen and out of date",
    ),
    Rule(
        "deps",
        8,
        r"failed to resolve reference:.+: not found",
        "container image tag was not found",
    ),
    Rule("flake", 9, r"suspected flake", "suspected flake"),
    Rule("flake", 8, r"exceeded timeout of \d+", "test exceeded its timeout"),
    Rule(
        "flake",
        8,
        r"timeout of \d+\s*m?s exceeded",
        "runner timed out waiting for the test",
    ),
    Rule(
        "flake",
        7,
        r"passed on (?:the |a )?(?:previous run|automatic rerun|rerun|retry)",
        "passed on a rerun",
    ),
    Rule("flake", 6, r"\bintermittent\b", "intermittent failure"),
    Rule("flake", 5, r"retry \d+ of \d+", "failed on a numbered retry"),
    Rule(
        "flake",
        6,
        r"(?<!nix )(?<!error: )\bflak(?:e(?!\.(?:nix|lock)\b)|y|iness)\b",
        "flake or flaky wording",
    ),
    Rule(
        "flake",
        8,
        r"\btoomanyrequests\b|you have reached your pull rate limit",
        "registry pull rate limit",
    ),
    Rule(
        "flake",
        8,
        r"timed out retrying after \d+",
        "Cypress timed out retrying",
    ),
    Rule(
        "flake",
        8,
        r"git lfs.*rate limit|smudge error:.*rate limit|error downloading object:.*rate limit",
        "Git LFS rate limit",
    ),
    Rule(
        "flake",
        8,
        r"unable to update registry|spurious network error",
        "Cargo registry could not be reached",
    ),
    Rule(
        "flake",
        8,
        r"error acquiring the state lock",
        "state lock is held",
    ),
    Rule(
        "flake",
        8,
        r"timed out waiting for the condition",
        "rollout timed out waiting for the condition",
    ),
    Rule(
        "flake",
        8,
        r"exceeded a secondary rate limit",
        "GitHub secondary rate limit",
    ),
    Rule(
        "flake",
        8,
        r"has timed out after \d+ minutes",
        "step timed out after its limit",
    ),
    Rule(
        "flake",
        8,
        r"Cypress App could not be downloaded|failed to download browser",
        "browser download failed",
    ),
    Rule(
        "flake",
        8,
        r"\bECONNRESET\b",
        "connection reset before a response",
    ),
    Rule(
        "flake",
        8,
        r"proxy\.golang\.org/.+: 502",
        "Go module proxy returned 502",
    ),
    Rule(
        "flake",
        8,
        r"503 Server Error|503 Service Unavailable",
        "package index returned 503",
    ),
    Rule(
        "flake",
        8,
        r"\bcontext deadline exceeded\b",
        "context deadline exceeded",
    ),
    Rule(
        "flake",
        8,
        r"\b429 too many requests\b",
        "registry returned 429",
    ),
    Rule(
        "flake",
        8,
        r"redis is loading the dataset",
        "Redis is still loading",
    ),
    Rule(
        "flake",
        8,
        r"failed to upload coverage",
        "coverage upload timed out",
    ),
    Rule(
        "flake",
        8,
        r"\bdatabase is locked\b",
        "database file is locked",
    ),
    Rule(
        "flake",
        8,
        r"\berror code: 520\b|web server returned an unknown error",
        "CDN returned 520 from the origin",
    ),
    Rule(
        "flake",
        8,
        r"too many requests for url: https://huggingface\.co",
        "model hub rate limit",
    ),
    Rule(
        "flake",
        8,
        r"error fetching repository|error occurred during the fetch of repository",
        "Bazel repository fetch failed",
    ),
    Rule(
        "flake",
        8,
        r"broker may not be available|timed out waiting for a node assignment",
        "Kafka broker is not ready",
    ),
    Rule(
        "flake",
        8,
        r"mongonetworkerror",
        "MongoDB connection was refused",
    ),
    Rule(
        "flake",
        8,
        r"slack api ratelimited",
        "Slack API rate limit",
    ),
    Rule(
        "flake",
        8,
        r"stack is currently locked",
        "Pulumi stack is locked",
    ),
    Rule(
        "flake",
        8,
        r"\bP1001\b",
        "database server could not be reached",
    ),
    Rule(
        "flake",
        8,
        r"notarization request failed: the request timed out",
        "Apple notarization request timed out",
    ),
    Rule(
        "flake",
        8,
        r"ssl certificate problem|server certificate verification failed|unable to get local issuer certificate|tls connection was non-properly terminated",
        "checkout TLS certificate verification failed",
    ),
    Rule(
        "flake",
        8,
        r"failed to (?:download|fetch) (?:the )?(?:external )?dataset|external host (?:timed out|timeout|connection reset)",
        "external dataset or host dependency failed",
    ),
    Rule(
        "flake",
        8,
        r"health ?check (?:failed|timed out)|service container \S+ failed to start|timed out waiting for \S+ to become healthy|timeout waiting for [^:\n]{0,80}inprogress",
        "service health check timed out",
    ),
    Rule(
        "flake",
        5,
        r"cannot run \S*hooks?\b|hook failed because checkout",
        "downstream hook did not run after checkout",
    ),
    Rule("test", 8, r"\bAssertionError\b", "AssertionError"),
    Rule("test", 7, r"expect\(received\)", "expect(received) mismatch"),
    Rule("test", 6, r"^\s*FAIL\s+\S", "FAIL path line"),
    Rule("test", 5, r"^\s*Expected:\s*\S", "expected vs received"),
    Rule("test", 5, r"^\s*Tests:\s+.*\bfailed\b", "Jest tests failed summary"),
    Rule(
        "test",
        7,
        r"^\s*FAILED\s+(?!asserting\b)(?!to\b)\S",
        "pytest FAILED line",
    ),
    Rule("test", 7, r"^\s*--- FAIL:", "Go test FAIL"),
    Rule("test", 5, r"\btest suites?:.*\bfailed\b", "test suite failed summary"),
    Rule("test", 7, r"failed asserting that", "PHPUnit assertion failed"),
    Rule("test", 7, r"^\s*Failure/Error:", "RSpec failure"),
    Rule("test", 7, r"test result:\s*FAILED", "cargo test result FAILED"),
    Rule(
        "test",
        8,
        r"Failed to parse \S+:\d+:\d+:",
        "linter rejected the source",
    ),
    Rule(
        "test",
        8,
        r"expected \S+ \d+, got \d+",
        "expected versus got",
    ),
    Rule(
        "test",
        8,
        r"\bSyntaxError:",
        "syntax error in source",
    ),
    Rule(
        "test",
        8,
        r"conflicting paths returned from getstaticpaths",
        "static export paths collide",
    ),
    Rule(
        "test",
        8,
        r"crashloopbackoff",
        "container is crash-looping",
    ),
    Rule(
        "test",
        8,
        r"analysis of target \S+ failed",
        "Bazel analysis failed",
    ),
    Rule(
        "test",
        8,
        r"quality gate status: failed",
        "quality gate failed",
    ),
    Rule(
        "test",
        8,
        r"forgot to run prettier",
        "formatter check failed",
    ),
    Rule(
        "test",
        8,
        r"error: cannot find symbol",
        "Java compiler cannot find a symbol",
    ),
    Rule(
        "test",
        8,
        r"\berror CS\d+:",
        "C# compiler rejected the source",
    ),
    Rule(
        "test",
        8,
        r"\berror TS\d+:",
        "TypeScript compiler rejected the source",
    ),
    Rule(
        "test",
        8,
        r"use of undeclared identifier|undeclared \(first use",
        "C or C++ name was not declared",
    ),
    Rule(
        "test",
        8,
        r"unresolved reference:",
        "Kotlin compiler rejected a reference",
    ),
    Rule(
        "test",
        8,
        r"cannot find '[^']+' in scope",
        "Swift compiler cannot find a name",
    ),
    Rule(
        "env",
        8,
        r"error MSB3644:",
        ".NET reference assemblies were not found",
    ),
    Rule(
        "test",
        8,
        r"command \"next build\" exited with|failed during stage 'building site'",
        "site build command failed",
    ),
    Rule(
        "test",
        8,
        r"conflicting migrations detected",
        "migration graph conflicts",
    ),
    Rule(
        "test",
        8,
        r"unable to merge graphql schema",
        "GraphQL schema could not be merged",
    ),
    Rule(
        "test",
        8,
        r"wasm-ld: error",
        "WebAssembly link failed",
    ),
    Rule(
        "test",
        8,
        r"error: could not compile `\S+",
        "compiler rejected the crate",
    ),
    Rule(
        "infra",
        9,
        r"javascript heap out of memory",
        "JavaScript heap out of memory",
    ),
    Rule("infra", 8, r"reached heap limit", "V8 reached the heap limit"),
    Rule("infra", 9, r"\bOOMKilled\b", "OOMKilled"),
    Rule("infra", 9, r"no space left on device", "no space left on device"),
    Rule("infra", 8, r"disk quota exceeded", "runner disk quota exceeded"),
    Rule("infra", 7, r"out of memory", "out of memory"),
    Rule(
        "infra",
        6,
        r"runner (?:process|has received).*(?:killed|shutdown)",
        "runner process killed or shut down",
    ),
    Rule(
        "infra",
        7,
        r"cannot connect to the docker daemon",
        "Docker daemon is not reachable",
    ),
    Rule(
        "infra",
        8,
        r"dial tcp: lookup|no such host|network is unreachable|tls handshake timeout|egress blocked|\bi/o timeout\b",
        "registry pull or egress blocked",
    ),
    Rule(
        "infra",
        8,
        r"temporary failure in name resolution|getaddrinfo|name or service not known|could not resolve host",
        "DNS name resolution failed",
    ),
    Rule(
        "infra",
        12,
        r"failed to restore cache(?: entry)?|cache restore failed",
        "actions cache restore failed",
    ),
    Rule(
        "infra",
        5,
        r"\bEACCES: permission denied\b",
        "cache path EACCES",
    ),
    Rule("infra", 7, r"^\s*killed\s*$", "kernel killed the process"),
    Rule(
        "infra",
        8,
        r"self-hosted runner lost communication|no runners? matching (?:the )?(?:specified )?labels|no runners available",
        "self-hosted runner is offline or unlabeled",
    ),
    Rule(
        "infra",
        8,
        r"filename too long|filename or extension is too long|pathtoolongexception",
        "path exceeds the filesystem limit",
    ),
    Rule(
        "infra",
        8,
        r"exec format error|no match for platform in manifest|does not match the detected host platform",
        "runner architecture does not match the image",
    ),
    Rule(
        "infra",
        8,
        r"failed to compute cache key|layer does not exist",
        "docker build cache layer is missing",
    ),
    Rule(
        "infra",
        8,
        r"build context is larger than|the build context is too large",
        "Docker build context is too large",
    ),
    Rule(
        "infra",
        8,
        r"cache export failed",
        "BuildKit cache export failed",
    ),
    Rule(
        "infra",
        8,
        r"vm\.max_map_count.+(?:too low|increase|at least)",
        "host vm.max_map_count is too low",
    ),
    Rule(
        "infra",
        8,
        r"system integrity protection",
        "System Integrity Protection blocked the write",
    ),
    Rule(
        "infra",
        8,
        r"\bavc:\s*denied\b|apparmor=\"denied\"",
        "mandatory access control denied the process",
    ),
    Rule(
        "infra",
        8,
        r"imagepullbackoff",
        "container image pull is backing off",
    ),
    Rule(
        "infra",
        8,
        r"too many clients already|remaining connection slots are reserved",
        "database connection limit was reached",
    ),
    Rule(
        "infra",
        8,
        r"cannot connect to podman",
        "Podman socket is not available",
    ),
    Rule(
        "infra",
        8,
        r"port is already allocated",
        "host port is already allocated",
    ),
    Rule(
        "infra",
        8,
        r"failed to load cache: cache is corrupt|corrupt(?:ed)? .*(?:mypy_cache|\.mypy_cache)|mypy_cache.*corrupt",
        "type checker cache is corrupt",
    ),
    Rule(
        "infra",
        8,
        r"remote cache could not be reached|remote caching unavailable",
        "remote cache could not be reached",
    ),
    Rule(
        "infra",
        8,
        r"earthly daemon is not responding|failed to connect to engine",
        "build engine is disconnected",
    ),
    Rule(
        "infra",
        8,
        r"java\.lang\.OutOfMemoryError",
        "Java heap out of memory",
    ),
    Rule(
        "infra",
        8,
        r"\bMemoryError\b",
        "Python ran out of memory",
    ),
    Rule(
        "infra",
        8,
        r"failed to query remote cache",
        "remote build cache is unavailable",
    ),
    Rule(
        "infra",
        8,
        r"NAR hash mismatch",
        "Nix store path hash does not match",
    ),
    Rule(
        "infra",
        8,
        r"failed to download resource",
        "Homebrew bottle download failed",
    ),
    Rule(
        "infra",
        8,
        r"E: Failed to fetch https?://\S+\s+404\b",
        "package mirror returned 404",
    ),
    Rule(
        "infra",
        9,
        r"failed to allocate \d+ bytes|ld terminated with signal 9",
        "linker ran out of memory",
    ),
    Rule(
        "infra",
        8,
        r"no devices/emulators found",
        "no Android device or emulator is attached",
    ),
    Rule(
        "infra",
        8,
        r"unable to boot device",
        "iOS simulator failed to boot",
    ),
    Rule(
        "infra",
        8,
        r"exceeded the maximum execution time",
        "job exceeded its execution limit",
    ),
    Rule(
        "infra",
        7,
        r"\bexit code 137\b",
        "process exited with code 137",
    ),
    Rule(
        "unknown",
        5,
        r"higher priority waiting request|concurrency group \S+ dropped this run",
        "concurrency group canceled the run",
    ),
    Rule(
        "unknown",
        1,
        r"process completed with exit code",
        "process exited without a taxonomy signal",
    ),
)


COMPILED: tuple[tuple[Rule, re.Pattern[str]], ...] = tuple(
    (rule, rule.compile()) for rule in RULES
)


def _regex_internals() -> tuple[object, object] | None:
    """Return (parser_mod, constants_mod) across Python 3.9-3.13+, or None."""
    parser_mod = getattr(re, "_parser", None)
    constants_mod = getattr(re, "_constants", None)
    if parser_mod is not None and constants_mod is not None:
        return parser_mod, constants_mod
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            import sre_constants as constants_mod  # type: ignore[no-redef]
            import sre_parse as parser_mod  # type: ignore[no-redef]
        return parser_mod, constants_mod
    except ImportError:
        return None


def _parse_regex_tree(pattern: str) -> tuple[object, object] | None:
    internals = _regex_internals()
    if internals is None:
        return None
    parser_mod, constants_mod = internals
    try:
        tree = parser_mod.parse(pattern, re.IGNORECASE)  # type: ignore[attr-defined]
    except re.error:
        return None
    return tree, constants_mod


def _required_needles(pattern: str) -> tuple[str, ...] | None:
    """Literals that must appear before a rule can match.

    ``None`` means the pattern is not safe to prefilter. A tuple is an OR:
    the line must contain at least one needle. Needles are lowercase.
    """
    parsed = _parse_regex_tree(pattern)
    if parsed is None:
        return None
    tree, constants = parsed
    literal_op = constants.LITERAL  # type: ignore[attr-defined]
    at_op = constants.AT  # type: ignore[attr-defined]
    max_repeat_op = constants.MAX_REPEAT  # type: ignore[attr-defined]
    min_repeat_op = constants.MIN_REPEAT  # type: ignore[attr-defined]
    subpattern_op = constants.SUBPATTERN  # type: ignore[attr-defined]
    branch_op = constants.BRANCH  # type: ignore[attr-defined]

    def alternatives(seq: object) -> list[str] | None:
        try:
            items = list(seq)  # type: ignore[arg-type]
        except TypeError:
            return None
        prefix: list[str] = []
        for index, item in enumerate(items):
            if not isinstance(item, tuple) or len(item) != 2:
                break
            op, args = item
            if op is literal_op:
                prefix.append(chr(args).lower())
                continue
            if op is at_op:
                continue
            if op in (max_repeat_op, min_repeat_op):
                lo, _hi, _inner = args
                if lo == 0:
                    if len(prefix) >= 4:
                        return ["".join(prefix)]
                    prefix.clear()
                    continue
            pre = "".join(prefix)
            if op is subpattern_op and isinstance(args, tuple) and args:
                inner = alternatives(args[-1])
                if inner is None:
                    return [pre] if len(pre) >= 4 else None
                if index == len(items) - 1 and not pre:
                    return inner
                if len(pre) >= 4:
                    return [pre]
                return None
            if op is branch_op and index == len(items) - 1:
                found: list[str] = []
                for alt in args[1]:
                    alt_needles = alternatives(alt)
                    if not alt_needles:
                        return [pre] if len(pre) >= 4 else None
                    for piece in alt_needles:
                        combined = pre + piece
                        if len(combined) < 4:
                            return [pre] if len(pre) >= 4 else None
                        found.append(combined)
                return found or None
            return [pre] if len(pre) >= 4 else None
        word = "".join(prefix)
        return [word] if len(word) >= 4 else None

    found = alternatives(tree)
    if not found:
        return None
    return tuple(dict.fromkeys(found))


NEEDLES: tuple[tuple[str, ...] | None, ...] = tuple(
    _required_needles(rule.pattern) for rule, _pattern in COMPILED
)
_NEEDLE_RULES: dict[str, list[int]] = {}
for _index, _group in enumerate(NEEDLES):
    if not _group:
        continue
    for _needle in _group:
        _NEEDLE_RULES.setdefault(_needle, []).append(_index)
NEEDLE_RULES: dict[str, tuple[int, ...]] = {
    needle: tuple(indexes) for needle, indexes in _NEEDLE_RULES.items()
}
_ALL_NEEDLES = sorted(NEEDLE_RULES, key=len, reverse=True)
FAST_NEEDLES = (
    re.compile("|".join(re.escape(needle) for needle in _ALL_NEEDLES))
    if _ALL_NEEDLES
    else None
)
UNFILTERED: tuple[int, ...] = tuple(
    index for index, needles in enumerate(NEEDLES) if not needles
)


NEXT_STEPS: dict[str, tuple[str, ...]] = {
    "test": (
        "Open the failing test named in the evidence and compare expected vs received. Change the product code or the assertion, whichever the failure shows is wrong.",
        "Reproduce with the same command the job ran, then re-run that job. Do not delete or skip the test to force a green build.",
        "A second failure with a different assertion is a new hypothesis. Stop after two unsuccessful fix attempts.",
    ),
    "env": (
        "Treat the variable name in the evidence as the defect. Supply it through the job env or the right GitHub Actions environment. Do not invent a value and do not print the value.",
        "Check whether the secret is defined on the workflow environment named in the job. Repo-level secrets are not visible to every environment.",
        "Re-run the single failed job after the name is present. Stop if the next error names a different variable.",
    ),
    "deps": (
        "Align the versions quoted in the evidence, or regenerate the lockfile and commit it. Do not start with --force or --legacy-peer-deps.",
        "If npm ci reports that package.json and the lockfile are out of sync, update the lockfile. Do not replace npm ci with npm install in CI as the fix.",
        "Re-run the install job once. If the resolver reports a new conflict, stop and show both constraints.",
    ),
    "permissions": (
        "Name the missing permissions: scope from the evidence and suggest the narrowest grant that covers that API. Do not switch the job to a personal access token.",
        "Do not force-push, and do not widen permissions on a retry loop.",
        "Re-run the job after the workflow change. A 403 from a different API is a new finding, not a cue to grant write-all.",
    ),
    "flake": (
        "Quote the timeout, rerun, checkout TLS, or external-dataset line before changing product logic. A pass on rerun is a flake signal, not a fix.",
        "Prefer a deterministic wait or isolating shared state over raising the timeout as the only edit.",
        "After a code change, rerun the test more than once if the user agrees. If it fails the same way every time, reclassify toward test or infra. Stop after two attempts.",
    ),
    "infra": (
        "Quote the host signal (heap, disk, runner killed, registry egress). Do not edit the assertion or the image tag to absorb an out-of-memory, disk-full, or blocked-pull failure.",
        "Suggest one resource change: a smaller build, fewer artifacts, a heap cap, or a larger runner class.",
        "One rerun is reasonable after a runner shutdown. A second identical host failure means report infra and stop.",
    ),
    "unknown": (
        "No v0 taxonomy signal was strong enough. Say that plainly and quote the last error line.",
        "Ask for the failed step name and the log lines above the exit code. Do not guess a category to sound decisive.",
        "Do not propose a drive-by refactor. Stop until there is a classifiable log.",
    ),
}
