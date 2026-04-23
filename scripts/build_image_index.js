#!/usr/bin/env node
'use strict';

const fs   = require('fs');
const path = require('path');

const INPUT  = path.join(__dirname, '../data/label_to_images.json');
const OUTPUT = path.join(__dirname, '../data/image_to_annotations.json');

const labelData = JSON.parse(fs.readFileSync(INPUT, 'utf8'));

// image filename → [{label, class_name, bboxes}]
const index = {};

for (const [label, entry] of Object.entries(labelData)) {
    for (const imgObj of (entry.images || [])) {
        if (!imgObj || !imgObj.image) continue;
        if (!index[imgObj.image]) index[imgObj.image] = [];
        index[imgObj.image].push({
            label,
            class_name: entry.class_name || '',
            bboxes: imgObj.bboxes || []
        });
    }
}

fs.writeFileSync(OUTPUT, JSON.stringify(index), 'utf8');

const keys = Object.keys(index);
console.log(`Written ${keys.length} image entries to ${OUTPUT}`);
