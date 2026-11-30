export type GitHubSourceOwnerRepo = {
  owner: string
  repo: string
}

export type GitHubIssueSourceError = {
  repoId: string
  repoPath: string
  source: GitHubSourceOwnerRepo
  message: string
}

export type GitHubIssueSourceFallback = {
  repoId: string
  repoPath: string
  repoLabel: string
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isSourceOwnerRepo(value: unknown): value is GitHubSourceOwnerRepo {
  return isRecord(value) && typeof value.owner === 'string' && typeof value.repo === 'string'
}

function readIssueError(value: unknown): { message: string } | null {
  return isRecord(value) && typeof value.message === 'string' ? { message: value.message } : null
}

export function extractGitHubIssueSourceError(
  repo: { id: string; path: string },
  envelope: unknown
): GitHubIssueSourceError | null {
  if (!isRecord(envelope)) {
    return null
  }
  const sources = isRecord(envelope.sources) ? envelope.sources : null
  const errors = isRecord(envelope.errors) ? envelope.errors : null
  if (!sources || !errors) {
    return null
  }
  const issueSource = isSourceOwnerRepo(sources.issues) ? sources.issues : null
  const issueError = readIssueError(errors.issues)
  if (!issueError || !issueSource) {
    return null
  }
  return {
    repoId: repo.id,
    repoPath: repo.path,
    source: issueSource,
    message: issueError.message
  }
}

export function extractGitHubIssueSourceFallback(
  repo: { id: string; path: string; displayName: string },
  envelope: unknown
): GitHubIssueSourceFallback | null {
  if (!isRecord(envelope) || envelope.issueSourceFellBack !== true) {
    return null
  }
  const sources = isRecord(envelope.sources) ? envelope.sources : null
  const prSource = sources && isSourceOwnerRepo(sources.prs) ? sources.prs : null
  return {
    repoId: repo.id,
    repoPath: repo.path,
    repoLabel: prSource ? `${prSource.owner}/${prSource.repo}` : repo.displayName
  }
}
