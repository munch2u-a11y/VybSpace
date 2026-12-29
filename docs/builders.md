# Working with builders

[Back to setup](../README.md#setup)

## Connect your coding agent

1. Open the same project in VybSpace and your coding agent. Open **Design**, choose the draft and select **Review blueprint → Connect MCP**.
2. Choose **Copy configuration**. Add the generated server to your agent’s local stdio MCP settings. If it already has an `mcpServers` section, merge the `vybspace` entry into it. For clients with a separate command and arguments list, copy those fields individually. Reconnect the client.
3. Ask your agent to read `vyb_skill` and `vyb_blueprint` and discuss the proposed changes. When you want it to implement the design, have it edit the open project with its own tools and call `vyb_check`. Run a pulse in VybSpace to confirm the observed path and output.

The server reads one linked design from the workspace’s `.vybspace/designs.json` on each tool call. Wait for **Saved in workspace** after edits. Ask the agent to read the blueprint again to see them. Switching or duplicating drafts leaves the connection on the original. The UI can be closed. No chat turn, Finch, model download or network listener is required.

Use **Connect MCP → Disconnect design** on the linked draft to invalidate that configuration. Remove its entry in your client as well. Disconnecting cannot erase data an agent has already received or change its independent file permissions. Keep the generated paths private and reconnect if you move either folder.

### Check the connection

- **No VybSpace tools appear.** Verify that the client can launch local stdio servers and read both folders. Use the generated command and arguments exactly, including the design ID. A path containing spaces is still one argument. If clipboard access is blocked, use Ctrl+C on the selected configuration.
- **The wrong design appears.** Ask for the workspace and name from `vyb_blueprint`. Open the desired draft and use **Review blueprint → Connect MCP** to generate its configuration. Replace the previous `vybspace` entry and reconnect. Disconnect the old draft separately to invalidate its link.
- **The design changed during a check.** Have the agent read `vyb_blueprint` again, review the differences and retry `vyb_check`. The server reads saved changes when called. It does not send edits to a conversation automatically.
- **A match is missing.** Compare the expected labels in **Review blueprint → Check source** with the actual functions and calls. Keep unrecognized routes visible as gaps. Do not add artificial calls to make the count go up.

## Optional in-app builder

The **top prompt** runs the agent in the open workspace. **Builder** on the right is the coding assistant. Review its attached board text before sending. The description changes with the selected source view, recording, subsystem or draft.

## From a sketch to working code

1. Use **Test clone** for an experiment. It copies Python files, skill instructions and requirements from a project with an `app.py` entry. It reuses the interpreter. Databases, weights, environment files and other assets can require separate setup. Check absolute paths and external accounts before running the copy.
2. Open **Palette** on the right. Drag a box onto the grid, a card or a dashed wire. To connect two boxes, select the source and drag a wire onto the destination. Confirm the direction, fields and timing. Dashed connections are proposals. Use **Draft options** to duplicate a design.
3. Use **Palette → + System** to make a reusable part. Test it with sample values, then choose **Save system**. Drag it from **My components** onto a prompt or wire in another blueprint. Each insertion creates an editable copy.
4. Wait for **Saved in workspace**. Review the blueprint. When you want an implementation, ask your agent to implement the steps, inspect its diff and run a prompt. In-app **Workspace changes** covers indexed text files only.

The component library can also show installed integrations. An n8n workflow import reads its graph without running the workflow. A linked Habitus checkout is a source reference. Use `--habitus /path/to/checkout` to select one. Names and connections may appear in the builder brief.

## Customize and test a component

Open **Palette** and double-click a design box or click a dashed wire. Choose **Behavior** to set an action, then **Test box** or **Test wire**. For example, select BM25, enter one reference per line and try a query. A line beginning with `2 |` gives that document twice the default weight. Adjust the threshold and test again. Expand the calculation to see the score before and after weighting.

Use **Save a copy** to keep the current settings independently of the draft. Choose **My components** for reuse across local agents or **Temporary palette** for this tab. Test a saved copy directly from the palette. **+ System** opens a separate draft with its own input. Add steps and a return, then test and save the whole system. Use the draft picker to return to your earlier design.

Tests use sample inputs and temporary records. A model action calls Ollama. A description alone cannot run a tool or an agent. Review the builder instructions to implement the design in the live workspace. Send a real prompt to verify the resulting code.

## Pick an in-app coding agent

- **Finch** uses Ollama and the bundled coding skill. Running Finch from the top prompt defaults to read-only tool use. In the Builder panel it can edit the open workspace. The Ollama group uses the same loop with another installed model. Tool calling depends on the model.
- **My agents** runs the selected Python agent from the target workspace. Resolve the builder’s own files relative to `__file__`. The environment provides `VYB_AGENT` for its own directory, `VYB_WORKSPACE` for the target, `VYB_PYTHON` for the target interpreter and `VYB_TOOLS` for the shared tool script.
- **Coding agents** detects installed Codex, Claude Code and Gemini CLIs. Configure each provider separately. For another trusted, noninteractive CLI, launch with `./vybspace --builder "My agent=my-cli --print"`. Use `{prompt}` to place the request in an argument, or omit it to read standard input.

A custom builder can use its own tools or return a single JSON object like the following one.

```json
{"vyb_tool":"read_file","args":{"path":"app.py"}}
```

VybSpace returns the tool result on the next invocation. Plain text ends the turn. Run `python3 "$VYB_TOOLS"` inside a builder session to list the shared operations.

## Explain a design to the builder

Use **Builder note** in a box or wire editor for exceptions to the default behavior. For example, on a BM25 wire you could write “Rank the available tool descriptions against the request. Return the best match without running it.” On the destination box, describe how to handle no matches. **Review blueprint** shows these instructions next to their owners. The in-app builder receives the current design at send time. External MCP clients read the linked design on request. The component library preserves notes on saved copies.

**Check source** compares the design with the Python reader. The builder panel also reports the comparison after a design turn. An exact label match establishes that the reader located a name and role. A wire match requires a labeled direct call between the two functions. Dynamic dispatch, sibling steps and queue transfers can remain unresolved. Run a pulse to check actual branches, values and effects.

In-app design turns also get a temporary, read-only connection to that turn’s blueprint. Codex receives a per-process configuration, including in /plan. Finch and other builders using the shared tool menu can request the same four operations. An MCP-capable custom builder can start the server with `python3 -B "$VYB_READER" --mcp` in its inherited environment. A command-line builder can invoke `python3 -B "$VYB_READER" vyb_check` directly. A builder with its own restricted tool menu still controls which tools it exposes.

| Tool | What it returns |
| --- | --- |
| `vyb_skill` | [Implementation and reader guide](../garage/skills/vybspace-builder/SKILL.md) |
| `vyb_blueprint` | The latest saved linked design or the in-app turn’s snapshot, including per-item notes, scopes, field mappings and action settings |
| `vyb_check` | A fresh comparison against indexed workspace source |
| `vyb_runtime` | The portable Python implementation of configured behaviors |

Use the builder’s permitted workspace tools for actual edits. In edit mode the shared tool `install_behavior_runtime` can copy the tested implementation to `behaviors.py` without replacing different existing code. On small local models, check the available context before combining long designs, source files and multiple tool results. Finch accepts `VYB_CONTEXT` at launch.

## Name a real operation

Put the label immediately above a function or above an assignment or multiline condition inside that function. The three fields give the role, display name and purpose.

```python
def validate_reply(answer):
    # vyb: formula | Reply length | Count characters after trimming the reply.
    length = len(answer.strip())

    # vyb: decision | Empty reply | Is the reply empty?
    if length == 0:
        raise ValueError("Empty reply")
```

Roles include `engine`, `memory`, `skill`, `tool`, `model`, `worker`, `decision`, `formula`, `prompt` and `output`. Labels explain intent. The trace comes from the running process. Keep the calculation in one place and give each operation its own line.

To label a real wire, put a comment on the line immediately before one resolvable local call inside the source function. For example, after computing the ranking, pass it to the reply function.

```python
# vyb-wire: BM25 | Send ranked tool descriptions without invoking them.
return deliver(ranked)
```

Keep the method before the separator identical to the wire method in Design. The comment cannot create a call or establish that the ranking math is correct.

## Access and recordings

**/plan** requests a read-only discussion. Codex uses its own planning session and sandbox. Other builders run under bubblewrap with a read-only host filesystem in planning mode. Editing makes the target writable. Builders may still read local files, inherit environment variables and reach network services. Only use trusted builders and workspaces.

**Model context** lets you opt into recording supported outgoing request bodies and detailed values for the next pulse. The request can contain private text and tool results. It cannot establish what the model server later templated or truncated. Even with detailed capture off, recordings can contain prompts, output, diagnostics, indexed source and selected metadata. Delete sensitive recordings through **Recordings** and review drafts and exports before sharing them.
