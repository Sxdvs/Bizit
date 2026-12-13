'use strict';

const reportKinds = ['passport', 'matching', 'pilot', 'handoff'];

class ReportEmblem extends HTMLElement {
    connectedCallback() {
        const kind = this.getAttribute('kind');
        if (this.firstElementChild || !reportKinds.includes(kind)) return;

        this.setAttribute('aria-hidden', 'true');
        const image = new Image(192, 192);
        image.alt = '';
        image.loading = 'lazy';
        image.decoding = 'async';
        image.src = '/static/report-art/' + kind + '.png';
        this.append(image);
    }
}

customElements.define('report-emblem', ReportEmblem);
