# Equilibrium Push Relay

Forwards scene changes from an Equilibrium hub to Apple's push service (APNs), to start and update **Live Activities** and to reload **widgets** and **controls**.

```mermaid
sequenceDiagram
    participant App as Equilibrium app
    participant Relay
    participant Hub
    participant APNs

    App->>Relay: POST /hubs (once per hub)
    Relay-->>App: secret
    App->>Hub: create a webhook with the secret
    App->>Relay: PUT /devices/{id} (push-to-start and widget tokens)
    App->>Relay: PUT /devices/{id}/controls (the push tokens of the device's controls)
    App->>Relay: PUT /devices/{id}/activities/{id} (per running activity)
    Hub->>Relay: POST /notify on every scene event
    Relay->>APNs: liveactivity, widgets and controls pushes
    APNs->>App: updates the activity, reloads widgets and controls
```

## The secret

`POST /hubs` returns a key and stores a hash, it belongs to the **hub**: the hub's webhook sends with it, and every app connected to that hub registers its devices with it.
Apps find it in the hub's webhook configuration. It goes in an `Authorization: Bearer <secret>` header.

## The hub's webhook

In the Equilibrium app's webhook settings: method `POST`, URL `https://<relay>/notify`, a header `Authorization: Bearer <secret>`, the events `scene.started` and `scene.stopped`, all scenes, JSON body:

```json
{
  "event": "{{ EVENT }}",
  "scene_id": "{{ SCENE_ID }}",
  "scene_name": "{{ SCENE_NAME }}",
  "hub_name": "{{ INSTANCE_NAME }}"
}
```

## What the relay stores

Hashes of the secrets, device ids, APNs tokens, the environment of each device, and the scene id of running activities. Scene names pass through to Apple but are not stored.