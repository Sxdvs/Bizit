import test from 'node:test';
import assert from 'node:assert/strict';
import {artwork,states} from '../../app/static/mascot/artwork.js';
import {canonicalState} from '../../app/static/mascot/bizai.js';
import {logoArtwork} from '../../app/static/mascot/logo-art.js';
const expected=['idle','joy','thinking','curious','surprised','confused','sad','concern','success','listening','speaking','voice','file','photo','error','sleep'];
test('all 15 supplied states plus sleep exist in both themes, with no executable SVG content',()=>{
    assert.deepEqual(states,expected);
    for(const theme of ['light','dark']){
        assert.deepEqual(Object.keys(artwork[theme]),expected);
        for(const state of expected){
            const svg=artwork[theme][state];
            assert.match(svg,new RegExp(`class="${state}"`));
            assert.doesNotMatch(svg,/<script\b|<style\b|<foreignObject\b|\son\w+=/i);
            assert.match(svg,/class="body-motion"/);
        }
    }
    assert.notEqual(artwork.dark.idle,artwork.light.idle);
});
test('old API states retain compatibility, exact process artwork resolves',()=>{
    assert.equal(canonicalState('done'),'success');assert.equal(canonicalState('pdf'),'file');
    for(const state of expected)assert.equal(canonicalState(state),state);
    assert.equal(canonicalState('unknown'),'idle');
});
test('the entrance uses the supplied custom vector outline rather than text/fonts',()=>{
    assert.match(logoArtwork,/viewBox="0 0 680 260"/);assert.match(logoArtwork,/fill="#E73446"/);
    assert.match(logoArtwork,/M0 0H98C145 0 173 24/);assert.doesNotMatch(logoArtwork,/<text\b|<script\b/);
});
