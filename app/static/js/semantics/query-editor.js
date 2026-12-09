// The SPARQL editor of the registry (YASGUI)
document.addEventListener('DOMContentLoaded', function () {
  const container = document.getElementById('query-editor');
  const endpoint = container.dataset.endpoint;

  new Yasgui(container, {
    requestConfig: { endpoint: endpoint, method: 'POST' },
    copyEndpointOnNewTab: true,
    endpointCatalogueOptions: { getData: function () { return [{ endpoint: endpoint }]; } },
  });
});
